"""Tests for src/analyze_nearby.py

How to run (from the main folder of the repository):
    pip install pytest
    python -m pytest -v

Idea: we give the script small, hand-made data where WE already know the
right answer, run it, and check that the script gives the same answer.
The real data in data/raw/ is never changed by these tests: every test
writes its own small files into a temporary folder (tmp_path) that pytest
creates and deletes for us.
"""
import math
import sys
from pathlib import Path

import pandas as pd
import pytest

# Let Python find the script in the src folder.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import analyze_nearby  # noqa: E402  (the script we are testing)


# ---------------------------------------------------------------------------
# Helper: build a tiny fake data set, point the script at it and run it
# ---------------------------------------------------------------------------
RUN_OLD = "2026-12-17 10:00:00 UTC"
RUN_NEW = "2026-12-18 10:00:00 UTC"


def price_row(run, station_no, price, brand="Shell", postcode="AA1 1AA",
              country="England", reported="2026-12-18T08:00:00.000Z"):
    """One line of e10_prices.csv (only the columns the script uses)."""
    return {
        "collection_datetime_utc": run,
        "station_no": station_no,
        "brand": brand,
        "postcode": postcode,
        "country": country,
        "price_per_litre_pence": price,
        "price_per_litre_gbp": None if price is None else round(price / 100, 4),
        "price_last_reported": reported,
    }


def station_row(station_no, search_postcode, lat, lon):
    """One line of stations.csv."""
    return {"station_no": station_no, "search_postcode": search_postcode,
            "latitude": lat, "longitude": lon}


def run_script(tmp_path, monkeypatch, prices, stations):
    """Write the fake files, run analyze_nearby.main() on them,
    and return the output table it saved."""
    raw = tmp_path / "e10_prices.csv"
    st = tmp_path / "stations.csv"
    pd.DataFrame(prices).to_csv(raw, index=False)
    pd.DataFrame(stations).to_csv(st, index=False)
    # monkeypatch = "for this test only, change these settings in the script"
    monkeypatch.setattr(analyze_nearby, "RAW", raw)
    monkeypatch.setattr(analyze_nearby, "STATIONS", st)
    monkeypatch.setattr(analyze_nearby, "OUT", tmp_path / "out")
    analyze_nearby.main()
    return pd.read_csv(tmp_path / "out" / "nearby_comparison.csv")


# ---------------------------------------------------------------------------
# 1. The distance function km()
# ---------------------------------------------------------------------------
def test_distance_same_point_is_zero():
    assert analyze_nearby.km(53.48, -2.24, 53.48, -2.24) == 0


def test_distance_manchester_to_london():
    # Manchester city centre to London city centre: about 262 km in a
    # straight line (checked on an online distance calculator).
    d = analyze_nearby.km(53.4808, -2.2426, 51.5074, -0.1278)
    assert d == pytest.approx(262, abs=3)


def test_distance_missing_coordinate_is_empty():
    assert math.isnan(analyze_nearby.km(53.48, None, 51.50, -0.12))


# ---------------------------------------------------------------------------
# 2. The main calculation, on hand-made data
# ---------------------------------------------------------------------------
def test_spread_saving_and_cheapest_dearest(tmp_path, monkeypatch):
    prices = [
        price_row(RUN_NEW, 1, 140.0, brand="Tesco", postcode="T1"),
        price_row(RUN_NEW, 2, 145.0, brand="Shell", postcode="S1"),
        price_row(RUN_NEW, 3, 142.0, brand="BP", postcode="B1"),
    ]
    stations = [station_row(1, "AREA A", 53.0, -2.0),
                station_row(2, "AREA A", 53.1, -2.0),
                station_row(3, "AREA A", 53.05, -2.0)]
    out = run_script(tmp_path, monkeypatch, prices, stations)

    assert len(out) == 1                     # one area
    row = out.iloc[0]
    assert row["stations"] == 3
    assert row["cheapest_station"] == "Tesco T1"
    assert row["dearest_station"] == "Shell S1"
    assert row["min_pence"] == 140.0
    assert row["max_pence"] == 145.0
    assert row["spread_pence"] == 5.0        # 145 - 140
    assert row["saving_50l_gbp"] == 2.50     # 5p x 50 litres = 250p = £2.50
    # 0.1 degree of latitude is about 11.1 km
    assert row["distance_km"] == pytest.approx(11.1, abs=0.1)
    # price reported 2 hours before collection = 0.1 days (rounded)
    assert row["cheapest_price_age_days"] == pytest.approx(0.1)


def test_only_latest_run_is_used(tmp_path, monkeypatch):
    prices = [
        # old run: big spread that must be IGNORED
        price_row(RUN_OLD, 1, 120.0), price_row(RUN_OLD, 2, 180.0),
        # latest run: spread of 3p
        price_row(RUN_NEW, 1, 140.0), price_row(RUN_NEW, 2, 143.0),
    ]
    stations = [station_row(1, "AREA A", 53.0, -2.0),
                station_row(2, "AREA A", 53.1, -2.0)]
    out = run_script(tmp_path, monkeypatch, prices, stations)

    assert out.iloc[0]["run_utc"] == RUN_NEW
    assert out.iloc[0]["spread_pence"] == 3.0


def test_area_with_one_station_is_skipped(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 140.0), price_row(RUN_NEW, 2, 143.0),
              price_row(RUN_NEW, 3, 150.0)]
    stations = [station_row(1, "AREA A", 53.0, -2.0),
                station_row(2, "AREA A", 53.1, -2.0),
                station_row(3, "AREA B", 55.0, -3.0)]   # alone in its area
    out = run_script(tmp_path, monkeypatch, prices, stations)

    assert list(out["search_area"]) == ["AREA A"]


def test_all_same_price(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 140.0), price_row(RUN_NEW, 2, 140.0)]
    stations = [station_row(1, "AREA A", 53.0, -2.0),
                station_row(2, "AREA A", 53.1, -2.0)]
    out = run_script(tmp_path, monkeypatch, prices, stations)

    row = out.iloc[0]
    assert row["spread_pence"] == 0
    assert row["saving_50l_gbp"] == 0
    assert row["dearest_station"] == "all same price"
    assert pd.isna(row["distance_km"])


def test_areas_sorted_biggest_spread_first(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 140.0), price_row(RUN_NEW, 2, 141.0),   # A: 1p
              price_row(RUN_NEW, 3, 140.0), price_row(RUN_NEW, 4, 149.0)]   # B: 9p
    stations = [station_row(1, "AREA A", 53.0, -2.0), station_row(2, "AREA A", 53.1, -2.0),
                station_row(3, "AREA B", 55.0, -3.0), station_row(4, "AREA B", 55.1, -3.0)]
    out = run_script(tmp_path, monkeypatch, prices, stations)

    assert list(out["search_area"]) == ["AREA B", "AREA A"]


def test_no_area_to_compare_still_writes_headers(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 140.0)]
    stations = [station_row(1, "AREA A", 53.0, -2.0)]
    out = run_script(tmp_path, monkeypatch, prices, stations)

    assert len(out) == 0
    assert list(out.columns) == analyze_nearby.COLUMNS


# ---------------------------------------------------------------------------
# 3. The data checks: bad data must produce a WARNING, not silence
# ---------------------------------------------------------------------------
def test_warning_for_wrongly_read_price(tmp_path, monkeypatch, capsys):
    # 1.449 instead of 144.9: a typical reading error
    prices = [price_row(RUN_NEW, 1, 1.449), price_row(RUN_NEW, 2, 144.9)]
    stations = [station_row(1, "AREA A", 53.0, -2.0),
                station_row(2, "AREA A", 53.1, -2.0)]
    run_script(tmp_path, monkeypatch, prices, stations)

    printed = capsys.readouterr().out        # what the script printed
    assert "WARNING" in printed
    assert "prices_outside_100_250p" in printed


def test_warning_for_old_price(tmp_path, monkeypatch, capsys):
    prices = [price_row(RUN_NEW, 1, 140.0, reported="2026-12-10T10:00:00.000Z"),  # 8 days old
              price_row(RUN_NEW, 2, 143.0)]
    stations = [station_row(1, "AREA A", 53.0, -2.0),
                station_row(2, "AREA A", 53.1, -2.0)]
    out = run_script(tmp_path, monkeypatch, prices, stations)

    assert "prices_older_than_3_days" in capsys.readouterr().out
    assert out.iloc[0]["cheapest_price_age_days"] == pytest.approx(8.0)


def test_clean_data_says_ok(tmp_path, monkeypatch, capsys):
    prices = [price_row(RUN_NEW, 1, 140.0), price_row(RUN_NEW, 2, 143.0)]
    stations = [station_row(1, "AREA A", 53.0, -2.0),
                station_row(2, "AREA A", 53.1, -2.0)]
    run_script(tmp_path, monkeypatch, prices, stations)

    assert "Data checks: OK" in capsys.readouterr().out


def test_station_listed_twice_stops_the_script(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 140.0), price_row(RUN_NEW, 2, 143.0)]
    stations = [station_row(1, "AREA A", 53.0, -2.0),
                station_row(1, "AREA A", 53.0, -2.0),   # same station twice
                station_row(2, "AREA A", 53.1, -2.0)]
    with pytest.raises(pd.errors.MergeError):
        run_script(tmp_path, monkeypatch, prices, stations)


# ---------------------------------------------------------------------------
# 4. Sanity checks on the REAL output (run the script first:
#    python src/analyze_nearby.py). Skipped if the file does not exist.
# ---------------------------------------------------------------------------
REAL_OUT = ROOT / "data" / "analysis" / "nearby_comparison.csv"


@pytest.mark.skipif(not REAL_OUT.exists(), reason="run src/analyze_nearby.py first")
def test_real_output_is_consistent():
    out = pd.read_csv(REAL_OUT)
    assert len(out) > 0
    assert (out["stations"] >= 2).all()
    assert (out["min_pence"] <= out["max_pence"]).all()
    # spread really is max - min, and saving really is spread x 50 litres
    assert ((out["max_pence"] - out["min_pence"]).round(1) == out["spread_pence"]).all()
    assert ((out["spread_pence"] * 50 / 100).round(2) == out["saving_50l_gbp"]).all()
    # stations of one area are within 10 miles (16 km) of the search postcode,
    # so two of them cannot be more than about 32 km apart
    assert (out["distance_km"].dropna() <= 33).all()
