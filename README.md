# UK E10 Fuel Price Monitor

**Business Programming group project, Option C: Automated Market Price Comparison.**

**Live dashboard: https://oleksainsights.github.io/UK-fuel-price-monitor/**

## In one minute: what is this?

Imagine a fuel company manager who wants to know, every morning, what competitors charge for petrol across the UK. Checking 30 petrol stations by hand would take hours. This project does that job automatically.

A small program (we call it **the robot**) runs on GitHub's computers **every 3 hours**, day and night, without anyone pressing a button. Each time, it:

1. visits a public UK fuel-price website (petrolprices.co.uk),
2. reads the current price of **E10 petrol** (normal unleaded) at **30 fixed petrol stations** in England, Scotland, Wales and Northern Ireland,
3. adds those 30 prices, with the date and time, to a spreadsheet file in this repository,
4. updates summary tables (cheapest, most expensive, averages by nation and brand, price over time).

A **dashboard** page shows it all as charts. It reads the data file directly from this repository every time it opens, so it is always up to date.

Over days and weeks, the spreadsheet grows into a price history that we can compare: cheapest and most expensive stations, differences between nations and brands, and how much a driver saves by choosing the cheapest station.

## Where do the prices come from?

| Source | What it is | How we use it |
|---|---|---|
| **petrolprices.co.uk** | A public website that shows fuel prices on a map | **Main source.** The robot reads the prices from it every 3 hours. |
| **UK Government Fuel Finder** | The official government service. By law, every UK petrol station must report a price change within 30 minutes. | **Background.** All UK fuel-price websites, including petrolprices.co.uk, take their prices from Fuel Finder, so one website is enough. |

**What happens behind the website:** when you open the petrolprices.co.uk map, the page quietly asks the website's server for a data file listing every station near the postcode, with prices. The robot asks for that same data file directly. That is faster and more reliable than reading the visible page.

**Why there is no automatic check against the official file:** the government's Fuel Finder file can be downloaded by a person from a link sent by email, but it refused our robot (error 403, "forbidden", tested 17 Dec 2026). We therefore rely on petrolprices.co.uk alone.

## What is where in this repository

```
UK-fuel-price-monitor/
├── README.md                     ← this page
├── requirements.txt              ← the Python add-ons the robot needs (requests, pandas)
├── config/
│   ├── stations.csv              ← the list of the 30 stations the robot follows
│   └── brand_types.csv           ← which brand is an oil major, forecourt chain, supermarket or independent
├── src/
│   ├── collect.py                ← the robot: collects website prices
│   ├── analyze.py                ← checks the data and makes the summary tables
│   └── analyze_nearby.py         ← compares nearby stations (run by hand)
├── data/
│   ├── raw/
│   │   ├── e10_prices.csv        ← THE MAIN DATA: 30 new rows every 3 hours
│   │   └── collection_log.csv    ← one line per run: how many stations were found
│   └── analysis/                 ← summary tables, rebuilt after every run (see below)
├── docs/
│   └── index.html                ← the dashboard (charts and table)
├── notebooks/
│   └── BP_E10_UK_prices_group_project.ipynb  ← Anastasiia Kochkina's source testing and first collection (Google Colab)
└── .github/workflows/
    └── collect.yml               ← the timetable: tells GitHub to run the robot every 3 hours
```

### What each file does, in plain words

**`config/stations.csv`: the shopping list.** One row per station: its number (1–30), nation, the postcode used to search for it, brand, the station's own postcode, its position on the map, and its ID in the government system. The robot follows exactly these 30 stations every time, so prices can be compared fairly over time.

**`src/collect.py`: the robot.** Step by step:
1. Reads the list of 30 stations.
2. For each of the 12 search postcodes (for example M1 1AE in Manchester), asks petrolprices.co.uk for all stations within 10 miles. This gives about 20–220 stations per postcode.
3. From those results, picks out our stations by matching postcode and brand.
4. Writes 30 new rows to `data/raw/e10_prices.csv`, one per station, with the price.
5. Writes one summary line to `data/raw/collection_log.csv`, for example "30 of 30 found, 0 errors".

It waits 3 seconds between requests so it doesn't overload the website. If one search fails, it keeps going with the others and writes the error into the log.

**`config/brand_types.csv`: brand groups.** Puts each brand into one group: *Oil major* (Shell, BP, Esso, Texaco), *Forecourt chain* (JET, Maxol, Applegreen, Circle K), *Supermarket* (Tesco, Sainsbury's, Asda) or *Independent* (single stations). Edit this file to change a group; everything else follows automatically.

**`src/analyze.py`: the analyst.** Runs straight after the robot. It does not change or delete any price. It:
1. checks the data and writes the results to `data/analysis/validation_report.csv`: number of rows and runs, missing prices, duplicates, prices outside a normal range (100–250p), brands without a group;
2. writes summary tables for the **latest run**, each with lowest, highest and average price, **spread** (highest minus lowest) and the **saving on a 50-litre tank** (spread × 50 litres): `summary_overall.csv`, `summary_by_nation.csv`, `summary_by_brand.csv`, `summary_by_brand_type.csv`;
3. writes `latest_by_station.csv` (all 30 stations, cheapest first) and `trend_by_run.csv` (average price per run for each nation and the UK, to show change over time).

**`src/analyze_nearby.py`: the neighbour comparison.** Added later and **run by hand (the robot does not run it)**. For the latest run, it compares the stations found by the same search postcode. For each area it shows the cheapest and dearest station, the spread, the saving on a 50-litre tank, the straight-line distance between the two stations, and how many days ago each price was last reported. It does not change or delete any price. It prints a short data check, for example how many prices are older than 3 days. The result is saved as `data/analysis/nearby_comparison.csv`.

**`docs/index.html`: the dashboard.** A web page that reads `data/raw/e10_prices.csv`, `config/brand_types.csv` and `config/stations.csv` from this repository every time it opens and calculates everything itself, so it always shows the latest prices. It has:
- **a period filter** at the top (latest collection, last 24 hours, last 7 days, all data, or your own from–to dates). It changes every number, chart, map and table on the page;
- **key numbers**: average, cheapest and most expensive station, spread, and the saving on a 50-litre tank;
- **average price by nation, brand type and brand**, each with a dashed UK-average line. **Click any bar** to see the stations in that group, their latest, average, lowest and highest prices, how often they changed price, how old each price is, and a price-history chart;
- **prices over time**, by nation and for the UK, with weekends shaded;
- **price changes**: every time a station changed its price, when, and by how much (competitor moves);
- **nearby comparison**: within each search area, the cheapest and the most expensive station, the possible saving and the distance between them (the same method as `src/analyze_nearby.py`);
- **price freshness**: how many days since each station last reported its price, with a list of prices older than 7 days;
- **a map** (nations shaded by average price, stations as dots) and **a sortable table** of all 30 stations.

**`.github/workflows/collect.yml`: the alarm clock.** Tells GitHub to start a fresh computer every 3 hours, install Python, run the robot and the analyst, and save the new data back into this repository. You can see every run under the **Actions** tab. To run it immediately, open Actions → "Collect E10 prices" → **Run workflow**.

**`notebooks/BP_E10_UK_prices_group_project.ipynb`: how it started.** Anastasiia Kochkina's Google Colab notebook. Part 1 tests five UK fuel websites to see which can be read automatically. Part 2 collects the first 30 station prices. See the next section.

## How the 30 stations were chosen

Anastasiia Kochkina first tested five UK fuel-price websites (fuel-finder.uk, confused.com, petrolprices.co.uk, petrolpal.co.uk, fuel-prices.eu). fuel-finder.uk blocked automated access. The other four returned prices. She chose **petrolprices.co.uk** as the source.

Her script found **221 stations** around a single postcode (M1 1AE, Manchester, within a 10-mile radius). The project needs about 20 stations for the UK, so she spread the sample across the four UK nations:

| Nation | Stations |
|---|---|
| England | 8 |
| Scotland | 8 |
| Wales | 7 |
| Northern Ireland | 7 |
| **Total** | **30** |

Her script searched city postcodes in each nation and **randomly selected at most 3 stations per postcode**. Her first run (17 Dec 2026) picked 30 stations around 12 postcodes: Manchester, Newcastle, Leeds, Glasgow, Edinburgh, Dundee, Newport, Bangor, Wrexham, Ballymena, Lisburn and Newry. They cover 13 brands, including Shell, BP, Esso, Texaco, Tesco, Sainsbury's, Asda, JET, Maxol, Applegreen and Circle K.

The robot now **keeps exactly these 30 stations** on every run. Picking new random stations each time would make it impossible to tell whether a price changed or the station did. Each station was also matched to its official government ID using the Fuel Finder file of 16 Dec 2026.

## What is in the main data file (`data/raw/e10_prices.csv`)

| Column | Meaning |
|---|---|
| collection_datetime_utc | When the robot collected the price (UTC = UK winter time) |
| station_no | Station number 1–30 (same as in `config/stations.csv`) |
| station_name, brand | Station name and brand |
| location, postcode | Address and postcode |
| country | England, Scotland, Wales or Northern Ireland |
| fuel_type | Always E10 |
| price_per_litre_pence | Price in pence per litre, e.g. 144.9 |
| price_per_litre_gbp | The same price in pounds, e.g. 1.449 |
| price_last_reported | When the station last reported this price to the government |
| source, source_url | The website and the exact address the robot asked |
| official_node_id | The station's ID in the government Fuel Finder system |
| status | ok = price found · no_price = station found but no E10 price · not_found = station missing that run |

## Running it on your own computer (optional)

You don't need to. GitHub runs it automatically. To try it yourself:
```bash
pip install -r requirements.txt
python src/collect.py
python src/analyze.py
python src/analyze_nearby.py
```

## Good practice we follow

- **Polite:** only 12 small requests every 3 hours, with a 3-second pause between them. The robot identifies itself honestly as this student project.
- **Allowed:** the website's robots.txt (its rules for robots) does not forbid these pages.
- **No personal data:** only public station prices and addresses.
- **Fair:** all 30 stations are always shown, with no brand favoured, as the Fuel Finder data terms require.
