"""Compare nearby stations: price spread within each search area.

Why: the UK-wide and per-nation spreads compare stations that can be hundreds
of kilometres apart. A driver can only choose between stations near each other.
The stations of one search postcode (e.g. M1 1AE, Manchester) were all found
within 10 miles (about 16 km) of that postcode, so two of them can be up to
about 32 km apart. We compare the stations of each search area with each other.

Reads  data/raw/e10_prices.csv and config/stations.csv (coordinates)
Writes data/analysis/nearby_comparison.csv :
  one row per search area with at least 2 stations: cheapest and dearest
  station, min / max price, spread, 50-litre saving, the straight-line
  distance (km) between the two stations, and how old each of the two prices
  is (days since the station last reported it). Latest run.

Notes
- Uses the latest collection run, like analyze.py.
- This script is run by hand; GitHub Actions does not run it.
- Like analyze.py, no prices are removed or changed. The full data checks are
  in analyze.py (validation_report.csv); this script prints a short check of
  the run it uses, so problems are visible when it is run on its own.
- Price age: since 2 Feb 2026 stations must report price changes to Fuel
  Finder within 30 minutes, so an old price often just means no change. But
  a Press Association analysis (July 2026) found 1,751 forecourts whose last
  price change was over a week old, and our data comes via
  petrolprices.co.uk, so old prices are counted in the checks and shown in
  the table. Missing, unreadable or impossible (negative) ages are counted too.
- Areas with fewer than 2 different stations are skipped (nothing to compare).
- If all stations in an area have the same price, the spread is 0, no station
  is named as dearest and the distance is left empty.
- If two stations share the lowest (or highest) price, the first one is shown;
  the spread is the same either way.
- Distances are straight lines, so driving distances are longer. If a station
  has no coordinates, the distance is left empty.
"""
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "e10_prices.csv"
STATIONS = ROOT / "config" / "stations.csv"
OUT = ROOT / "data" / "analysis"
TANK_LITRES = 50
OLD_PRICE_DAYS = 3
COLUMNS = ["run_utc", "search_area", "country", "stations",
           "cheapest_station", "min_pence", "cheapest_price_age_days",
           "dearest_station", "max_pence", "dearest_price_age_days",
           "spread_pence", "saving_50l_gbp", "distance_km"]


def km(lat1, lon1, lat2, lon2):
    """Straight-line distance between two points on the Earth (haversine formula).
    Returns an empty value (NaN) if a coordinate is missing."""
    if any(pd.isna(x) for x in [lat1, lon1, lat2, lon2]):
        return float("nan")
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    raw = pd.read_csv(RAW)
    stations = pd.read_csv(STATIONS)[["station_no", "search_postcode", "latitude", "longitude"]]
    # validate="many_to_one" stops the script if a station_no is listed twice in
    # stations.csv, because that would copy price rows.
    df = raw.merge(stations, on="station_no", how="left", validate="many_to_one")
    df["brand"] = df["brand"].fillna("")  # avoids "nan M1 1AE" in the table

    ok = df[df["price_per_litre_pence"].notna()]
    latest_run = ok["collection_datetime_utc"].max()
    latest = ok[ok["collection_datetime_utc"] == latest_run].copy()

    # Price age in days: collection time minus the time the station last reported the price.
    collected = pd.to_datetime(latest["collection_datetime_utc"], utc=True, errors="coerce")
    # format="ISO8601" reads dates with or without milliseconds; unreadable dates become empty
    reported = pd.to_datetime(latest["price_last_reported"], utc=True, errors="coerce", format="ISO8601")
    latest["price_age_days"] = ((collected - reported).dt.total_seconds() / 86400).round(1)

    # ---- short check of this run (reported, nothing deleted) ----
    price = latest["price_per_litre_pence"]
    checks = {
        # a price read wrongly (e.g. 1.449 instead of 144.9) would create a fake spread
        "prices_outside_100_250p": int(((price < 100) | (price > 250)).sum()),
        # the gbp column is calculated from pence in collect.py, so this only
        # catches a file edited by hand; 0.01 allows for tiny rounding differences
        "pence_gbp_mismatch": int(((price - latest["price_per_litre_gbp"] * 100).abs() > 0.01).sum()),
        "duplicate_rows_same_station": int(latest["station_no"].duplicated().sum()),
        # groupby below would drop these silently
        "stations_not_in_stations_csv": int(latest["search_postcode"].isna().sum()),
        "stations_without_coordinates": int(latest[["latitude", "longitude"]].isna().any(axis=1).sum()),
        # an old price may still be correct (no change), but a driver should check it first
        f"prices_older_than_{OLD_PRICE_DAYS}_days": int((latest["price_age_days"] > OLD_PRICE_DAYS).sum()),
        # empty or unreadable report date: no age, so the check above cannot count it
        "prices_without_report_date": int(latest["price_age_days"].isna().sum()),
        # reported after our collection: a date or clock error
        "prices_with_negative_age": int((latest["price_age_days"] < 0).sum()),
    }
    problems = {name: n for name, n in checks.items() if n}
    print("Data checks:", "OK" if not problems else f"WARNING {problems}")

    rows = []
    for area, g in latest.groupby("search_postcode"):
        if g["station_no"].nunique() < 2:  # nunique: a duplicate row is not a second station
            continue
        lo = g.loc[g["price_per_litre_pence"].idxmin()]
        hi = g.loc[g["price_per_litre_pence"].idxmax()]
        same_price = lo["price_per_litre_pence"] == hi["price_per_litre_pence"]  # compare before rounding
        spread = round(hi["price_per_litre_pence"] - lo["price_per_litre_pence"], 1)
        rows.append({
            "run_utc": latest_run,
            "search_area": area,
            "country": ", ".join(sorted(g["country"].dropna().unique())),  # normally one nation
            "stations": g["station_no"].nunique(),
            "cheapest_station": f'{lo["brand"]} {lo["postcode"]}',
            "min_pence": lo["price_per_litre_pence"],
            "cheapest_price_age_days": lo["price_age_days"],
            "dearest_station": "all same price" if same_price else f'{hi["brand"]} {hi["postcode"]}',
            "max_pence": hi["price_per_litre_pence"],
            "dearest_price_age_days": float("nan") if same_price else hi["price_age_days"],
            "spread_pence": spread,
            "saving_50l_gbp": round(spread * TANK_LITRES / 100, 2),
            "distance_km": float("nan") if same_price else
                           round(km(lo["latitude"], lo["longitude"], hi["latitude"], hi["longitude"]), 1),
        })

    # columns=COLUMNS keeps the headers even when no area can be compared
    nearby = pd.DataFrame(rows, columns=COLUMNS)
    nearby = nearby.sort_values(["spread_pence", "search_area"], ascending=[False, True])
    nearby.to_csv(OUT / "nearby_comparison.csv", index=False)

    print(f"Latest run {latest_run}: {len(latest)} prices, {len(nearby)} areas compared")
    print(nearby.to_string(index=False) if len(nearby) else "No area has 2 or more stations.")


if __name__ == "__main__":
    main()
