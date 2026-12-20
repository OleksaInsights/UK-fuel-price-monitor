"""Independent tests for src/analyze.py

How to run (from the main folder of the repository):
    py -m pytest -v

Same idea as test_analyze_nearby.py: small invented data where we know the
right answer in advance. The real data is never changed: every test writes
its own files into a temporary folder (tmp_path).

Results you will see:
  PASSED   the script does what it promises
  XFAIL    "expected to fail": a known problem that these tests found
           (see section 4). It does not affect the numbers in our report,
           because our real data does not contain these cases.
"""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import analyze  # noqa: E402  (the script we are testing)


# ---------------------------------------------------------------------------
# Helper: build a tiny fake data set, point the script at it and run it
# ---------------------------------------------------------------------------
RUN_OLD = "2026-12-17 10:00:00 UTC"
RUN_NEW = "2026-12-18 10:00:00 UTC"

BRAND_TYPES = [
    {"brand": "Shell", "brand_type": "Oil major"},
    {"brand": "BP", "brand_type": "Oil major"},
    {"brand": "Tesco", "brand_type": "Supermarket"},
]


def price_row(run, station_no, price, brand="Shell", country="England"):
    """One line of e10_prices.csv (only the columns analyze.py uses)."""
    return {
        "collection_datetime_utc": run,
        "station_no": station_no,
        "station_name": f"Station {station_no}",
        "brand": brand,
        "country": country,
        "postcode": f"P{station_no}",
        "price_per_litre_pence": price,
    }


def run_script(tmp_path, monkeypatch, prices, brand_types=BRAND_TYPES):
    """Write the fake files, run analyze.main() on them and return all the
    tables it saved, by name, e.g. result["summary_overall"]."""
    raw = tmp_path / "e10_prices.csv"
    types = tmp_path / "brand_types.csv"
    pd.DataFrame(prices).to_csv(raw, index=False)
    pd.DataFrame(brand_types).to_csv(types, index=False)
    monkeypatch.setattr(analyze, "RAW", raw)
    monkeypatch.setattr(analyze, "TYPES", types)
    monkeypatch.setattr(analyze, "OUT", tmp_path / "out")
    analyze.main()
    return {f.stem: pd.read_csv(f) for f in (tmp_path / "out").glob("*.csv")}


def check(result, name):
    """Read one value from validation_report.csv, e.g. check(result, "total_rows")."""
    report = result["validation_report"]
    return report.loc[report["check"] == name, "value"].iloc[0]


# ---------------------------------------------------------------------------
# 1. The calculations, checked against answers worked out by hand
# ---------------------------------------------------------------------------
def test_overall_summary_hand_calculated(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 140.0),
              price_row(RUN_NEW, 2, 145.0),
              price_row(RUN_NEW, 3, 150.0)]
    row = run_script(tmp_path, monkeypatch, prices)["summary_overall"].iloc[0]

    assert row["stations"] == 3
    assert row["min_pence"] == 140.0
    assert row["max_pence"] == 150.0
    assert row["average_pence"] == 145.0      # (140 + 145 + 150) / 3
    assert row["spread_pence"] == 10.0        # 150 - 140
    assert row["saving_50l_gbp"] == 5.00      # 10p x 50 litres = 500p = £5.00


def test_summary_by_nation_cheapest_first(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 140.0, country="England"),
              price_row(RUN_NEW, 2, 150.0, country="England"),
              price_row(RUN_NEW, 3, 130.0, country="Wales")]
    nations = run_script(tmp_path, monkeypatch, prices)["summary_by_nation"]

    assert list(nations["country"]) == ["Wales", "England"]   # cheapest average first
    england = nations[nations["country"] == "England"].iloc[0]
    assert england["stations"] == 2
    assert england["average_pence"] == 145.0


def test_latest_by_station_cheapest_first(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 150.0),
              price_row(RUN_NEW, 2, 130.0),
              price_row(RUN_NEW, 3, 140.0)]
    table = run_script(tmp_path, monkeypatch, prices)["latest_by_station"]

    assert list(table["station_no"]) == [2, 3, 1]


def test_summaries_use_latest_run_but_trend_uses_all_runs(tmp_path, monkeypatch):
    prices = [price_row(RUN_OLD, 1, 120.0), price_row(RUN_OLD, 2, 130.0),   # old: average 125
              price_row(RUN_NEW, 1, 140.0), price_row(RUN_NEW, 2, 150.0)]   # new: average 145
    result = run_script(tmp_path, monkeypatch, prices)

    overall = result["summary_overall"].iloc[0]
    assert overall["run_utc"] == RUN_NEW
    assert overall["average_pence"] == 145.0      # the old run is not mixed in

    trend = result["trend_by_run"]
    assert len(trend) == 2                        # one line per run
    assert list(trend["UK"]) == [125.0, 145.0]


# ---------------------------------------------------------------------------
# 2. Brand types
# ---------------------------------------------------------------------------
def test_unknown_brand_becomes_unclassified_and_is_reported(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 140.0, brand="Shell"),
              price_row(RUN_NEW, 2, 145.0, brand="Jet")]   # Jet is not in brand_types
    result = run_script(tmp_path, monkeypatch, prices)

    types = result["summary_by_brand_type"]
    assert "Unclassified" in list(types["brand_type"])
    assert check(result, "brands_without_type") == 1


# ---------------------------------------------------------------------------
# 3. The validation report: problems are counted, nothing is deleted
# ---------------------------------------------------------------------------
def test_validation_counts_duplicates_and_wrong_prices(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 140.0),
              price_row(RUN_NEW, 1, 140.0),     # same station twice in one run
              price_row(RUN_NEW, 2, 1.449)]     # read wrongly: 1.449 instead of 144.9
    result = run_script(tmp_path, monkeypatch, prices)

    assert check(result, "total_rows") == 3     # nothing deleted
    assert check(result, "duplicate_rows_same_run_same_station") == 1
    assert check(result, "prices_outside_100_250p") == 1


def test_failed_latest_run_falls_back_to_previous_run(tmp_path, monkeypatch):
    # Edge case: the newest run collected no prices at all (e.g. website down).
    # The summaries then show the previous run. This is acceptable because
    # run_utc says which run is shown, but a reader must look at that column.
    prices = [price_row(RUN_OLD, 1, 140.0), price_row(RUN_OLD, 2, 150.0),
              price_row(RUN_NEW, 1, None), price_row(RUN_NEW, 2, None)]
    result = run_script(tmp_path, monkeypatch, prices)

    assert result["summary_overall"].iloc[0]["run_utc"] == RUN_OLD
    assert check(result, "rows_without_price") == 2


# ---------------------------------------------------------------------------
# 4. Known problems found by these tests (marked "xfail" = expected to fail)
#    Each test describes what SHOULD happen. Today the script does something
#    else, so the test fails, and pytest shows it as XFAIL instead of an error.
#    If someone fixes the script, pytest will say so (strict=True).
# ---------------------------------------------------------------------------
@pytest.mark.xfail(strict=True, reason="a brand listed twice in brand_types.csv copies price rows")
def test_brand_listed_twice_in_brand_types_does_not_change_results(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 140.0, brand="Shell"),
              price_row(RUN_NEW, 2, 150.0, brand="Tesco")]
    types = BRAND_TYPES + [{"brand": "Shell", "brand_type": "Oil major"}]   # Shell twice
    row = run_script(tmp_path, monkeypatch, prices, types)["summary_overall"].iloc[0]

    # Should be 2 stations, average 145.0. Today: 3 stations, average 143.3,
    # because the Shell price is counted twice.
    assert row["stations"] == 2
    assert row["average_pence"] == 145.0


@pytest.mark.xfail(strict=True, reason="a station with an empty brand disappears from summary_by_brand")
def test_station_without_brand_is_not_lost(tmp_path, monkeypatch):
    prices = [price_row(RUN_NEW, 1, 140.0, brand="Shell"),
              price_row(RUN_NEW, 2, 150.0, brand=None)]   # brand missing
    result = run_script(tmp_path, monkeypatch, prices)

    # The overall summary counts 2 stations, so the brand table should too.
    assert result["summary_by_brand"]["stations"].sum() == 2


# ---------------------------------------------------------------------------
# 5. Consistency of the REAL output (run "py src/analyze.py" first)
# ---------------------------------------------------------------------------
REAL = ROOT / "data" / "analysis"


@pytest.mark.skipif(not (REAL / "summary_overall.csv").exists(), reason="run src/analyze.py first")
def test_real_output_is_consistent():
    overall = pd.read_csv(REAL / "summary_overall.csv").iloc[0]
    nations = pd.read_csv(REAL / "summary_by_nation.csv")
    stations = pd.read_csv(REAL / "latest_by_station.csv")

    # the parts add up to the whole
    assert nations["stations"].sum() == overall["stations"]
    assert len(stations) == overall["stations"]
    # cheapest and dearest station match the overall min and max
    assert stations["price_per_litre_pence"].min() == overall["min_pence"]
    assert stations["price_per_litre_pence"].max() == overall["max_pence"]
    # spread and saving are calculated correctly
    assert round(overall["max_pence"] - overall["min_pence"], 1) == overall["spread_pence"]
    assert round(overall["spread_pence"] * 50 / 100, 2) == overall["saving_50l_gbp"]
