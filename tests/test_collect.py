"""Independent tests for src/collect.py

How to run (from the main folder of the repository):
    py -m pytest -v

These tests NEVER contact petrolprices.co.uk. For the length of each test,
the function search() (the only part that talks to the website) is replaced
by a fake one that returns invented answers. This is called "mocking".
The pause between requests (time.sleep) is replaced too, so the tests are fast.
The real data files are never changed: everything is written to tmp_path.
"""
import csv
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import collect  # noqa: E402  (the script we are testing)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def our_station(no, area, brand, postcode, lat=53.0, lon=-2.0, country="England"):
    """One line of config/stations.csv: a station WE want to track."""
    return {"station_no": no, "country": country, "search_postcode": area,
            "brand": brand, "postcode": postcode, "latitude": lat,
            "longitude": lon, "official_node_id": f"node{no}"}


def website_station(brand, postcode, price, lat=53.0, lon=-2.0):
    """One station as the website's answer describes it (invented)."""
    return {"name": f"{brand} Station", "address": "1 Test Road", "brand": brand,
            "postcode": postcode, "latitude": lat, "longitude": lon,
            "prices": {"E10": price} if price is not None else {},
            "price_last_reported": "2026-12-18T08:00:00.000Z"}


def run_collect(tmp_path, monkeypatch, stations, website):
    """Run collect.main() with a FAKE website.

    website = {search postcode: list of website stations}, or an Exception
    to make the search for that postcode fail (e.g. website down).
    Returns (prices table, log table, list of searched postcodes, list of pauses).
    """
    stations_file = tmp_path / "stations.csv"
    with open(stations_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(stations[0]))
        writer.writeheader()
        writer.writerows(stations)

    searched, pauses = [], []

    def fake_search(postcode):
        searched.append(postcode)
        answer = website[postcode]
        if isinstance(answer, Exception):
            raise answer
        return answer, f"https://fake.test/?location={postcode}"

    monkeypatch.setattr(collect, "STATIONS_FILE", stations_file)
    monkeypatch.setattr(collect, "PRICES_FILE", tmp_path / "e10_prices.csv")
    monkeypatch.setattr(collect, "LOG_FILE", tmp_path / "collection_log.csv")
    monkeypatch.setattr(collect, "search", fake_search)
    monkeypatch.setattr(collect.time, "sleep", pauses.append)   # remember, don't wait

    collect.main()
    prices = pd.read_csv(tmp_path / "e10_prices.csv")
    log = pd.read_csv(tmp_path / "collection_log.csv")
    return prices, log, searched, pauses


# ---------------------------------------------------------------------------
# 1. Finding the right station in the website's answer: find_station()
# ---------------------------------------------------------------------------
WANTED = our_station(1, "M1 1AE", "Shell", "OL8 1SY", lat=53.5379, lon=-2.1260)


def test_finds_station_by_postcode_and_brand():
    results = [website_station("BP", "M4 4EX", 140.0),
               website_station("Shell", "OL8 1SY", 150.9, lat=53.5379, lon=-2.1260)]
    assert collect.find_station(WANTED, results)["prices"]["E10"] == 150.9


def test_postcode_spelling_does_not_matter():
    # "ol8 1sy" and "OL81SY" are the same postcode as "OL8 1SY"
    results = [website_station("Shell", "ol81sy", 150.9)]
    assert collect.find_station(WANTED, results) is not None


def test_brand_renamed_but_same_place_is_still_found():
    # The website now calls the station "Shell Recharge", but it is at the
    # same postcode and the same map point, so it is the same station.
    results = [website_station("Shell Recharge", "OL8 1SY", 150.9, lat=53.5380, lon=-2.1261)]
    assert collect.find_station(WANTED, results) is not None


def test_different_station_with_same_postcode_is_not_taken():
    # Same postcode, different brand AND about 1 km away: a different station.
    results = [website_station("Esso", "OL8 1SY", 139.9, lat=53.5469, lon=-2.1260)]
    assert collect.find_station(WANTED, results) is None


# ---------------------------------------------------------------------------
# 2. A normal run, with a fake website
# ---------------------------------------------------------------------------
STATIONS = [our_station(1, "AREA A", "Shell", "A1"),
            our_station(2, "AREA A", "Tesco", "A2"),
            our_station(3, "AREA B", "BP", "B1")]


def test_normal_run(tmp_path, monkeypatch):
    website = {"AREA A": [website_station("Shell", "A1", 144.9),
                          website_station("Tesco", "A2", 139.9)],
               "AREA B": [website_station("BP", "B1", 149.9)]}
    prices, log, searched, pauses = run_collect(tmp_path, monkeypatch, STATIONS, website)

    assert len(prices) == 3                                  # one row per station
    assert list(prices["status"]) == ["ok", "ok", "ok"]
    first = prices.iloc[0]
    assert first["price_per_litre_pence"] == 144.9
    assert first["price_per_litre_gbp"] == 1.449            # 144.9p = £1.449
    log_row = log.iloc[0]
    assert log_row["stations_expected"] == 3
    assert log_row["stations_found"] == 3
    assert log_row["searches_failed"] == 0


def test_one_search_per_area_with_a_pause(tmp_path, monkeypatch):
    # Responsible collection: 3 stations but only 2 areas -> only 2 requests,
    # each followed by a 3-second pause.
    website = {"AREA A": [website_station("Shell", "A1", 144.9),
                          website_station("Tesco", "A2", 139.9)],
               "AREA B": [website_station("BP", "B1", 149.9)]}
    _, _, searched, pauses = run_collect(tmp_path, monkeypatch, STATIONS, website)

    assert searched == ["AREA A", "AREA B"]
    assert pauses == [3, 3]


def test_second_run_adds_rows_and_keeps_old_ones(tmp_path, monkeypatch):
    website = {"AREA A": [website_station("Shell", "A1", 144.9),
                          website_station("Tesco", "A2", 139.9)],
               "AREA B": [website_station("BP", "B1", 149.9)]}
    run_collect(tmp_path, monkeypatch, STATIONS, website)
    prices, log, _, _ = run_collect(tmp_path, monkeypatch, STATIONS, website)

    assert len(prices) == 6        # 3 + 3: nothing overwritten, header only once
    assert len(log) == 2


# ---------------------------------------------------------------------------
# 3. When something goes wrong
# ---------------------------------------------------------------------------
def test_failed_search_does_not_stop_the_run(tmp_path, monkeypatch):
    website = {"AREA A": ConnectionError("website not reachable"),   # this search fails
               "AREA B": [website_station("BP", "B1", 149.9)]}
    prices, log, _, _ = run_collect(tmp_path, monkeypatch, STATIONS, website)

    # area B was still collected
    assert prices[prices["station_no"] == 3].iloc[0]["status"] == "ok"
    # the error is written into the log
    log_row = log.iloc[0]
    assert log_row["stations_found"] == 1
    assert log_row["searches_ok"] == 1
    assert log_row["searches_failed"] == 1
    assert "AREA A" in log_row["errors"]


def test_station_without_e10_price(tmp_path, monkeypatch):
    website = {"AREA A": [website_station("Shell", "A1", None),     # no E10 price
                          website_station("Tesco", "A2", 139.9)],
               "AREA B": [website_station("BP", "B1", 149.9)]}
    prices, log, _, _ = run_collect(tmp_path, monkeypatch, STATIONS, website)

    shell = prices[prices["station_no"] == 1].iloc[0]
    assert shell["status"] == "no_price"
    assert pd.isna(shell["price_per_litre_pence"])            # left empty, not 0
    assert log.iloc[0]["stations_found"] == 2


def test_run_with_no_prices_at_all_stops_with_an_error(tmp_path, monkeypatch):
    # If nothing at all is collected, the script must stop with an error, so
    # GitHub Actions shows a red cross instead of a green tick.
    website = {"AREA A": ConnectionError("down"), "AREA B": ConnectionError("down")}
    with pytest.raises(SystemExit):
        run_collect(tmp_path, monkeypatch, STATIONS, website)
    # ...but the failed run is still written into the log first
    log = pd.read_csv(tmp_path / "collection_log.csv")
    assert log.iloc[0]["searches_failed"] == 2


# ---------------------------------------------------------------------------
# 4. The real station list (config/stations.csv)
# ---------------------------------------------------------------------------
def test_real_station_list_is_complete():
    stations = pd.read_csv(ROOT / "config" / "stations.csv")
    assert len(stations) == 30
    assert stations["station_no"].is_unique
    assert stations["search_postcode"].nunique() == 12     # 12 requests per run
    assert stations[["latitude", "longitude", "postcode", "brand"]].notna().all().all()
