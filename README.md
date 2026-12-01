# Soda Core + DuckDB · Data quality of the Île-de-France Mobilités GTFS feed

[![IDFM GTFS Data Quality](https://github.com/Admane96/soda-gtfs-idfm/actions/workflows/gtfs-quality.yml/badge.svg)](https://github.com/Admane96/soda-gtfs-idfm/actions/workflows/gtfs-quality.yml)
[![Report](https://img.shields.io/badge/report-amineadmane.fr-2c4fd8)](https://amineadmane.fr/soda-gtfs-idfm/)

Île-de-France Mobilités (IDFM) publishes the timetable of every metro, RER, tram and bus of the Paris region as a
**GTFS** feed: 14 CSV files, 150 MB zipped, **12.4 million stop times**, refreshed three times a day. Journey
planners, maps and passenger apps all consume it, so a broken row ends up as a wrong departure time on someone's phone.

This project checks that feed with **133 Soda Core data-contract checks** run on **DuckDB**, and proves the checks
work with **281 pytest tests**, including **36 anomaly-injection tests**: each defect planted in a copy of the data must be caught by its own check.

**Live report:** <https://amineadmane.fr/soda-gtfs-idfm/>

| | |
|---|---|
| Data | [IDFM open data, "Offre horaires TC GTFS IDFM"](https://data.iledefrance-mobilites.fr/explore/dataset/offre-horaires-tc-gtfs-idfm/) (ODbL) |
| Standard | [GTFS Schedule reference](https://gtfs.org/documentation/schedule/reference/) |
| Data quality | Soda Core 4 data contracts (YAML), DuckDB 1.5 |
| Tests | pytest (file checks, contracts, anomaly injection, SQL helpers, report) |
| CI | GitHub Actions on every push and every weekday morning, report on GitHub Pages |

## What is checked

Every GTFS file has its own Soda contract in [`contracts/`](contracts/). Each check carries a rule id (e.g. `ST15`)
and a data quality dimension, used to group the results in the report.

| Dimension | Checks | Examples |
|---|---:|---|
| Validity | 40 | `route_type` is a GTFS value, times are `H:MM:SS`, dates are real `YYYYMMDD` dates, colours are 6-digit hex |
| Completeness | 23 | ids and names filled, `min_transfer_time` given when `transfer_type` is 2 |
| Integrity (referential) | 18 | every `stop_times.trip_id` exists in `trips`, every `trips.service_id` is declared in a calendar |
| Consistency | 12 | times never go backwards along a trip, a station has no parent, `end_date` ≥ `start_date` |
| Plausibility | 12 | metro hop ≤ 80 km/h, RER hop ≤ 140 km/h, stops inside Île-de-France, WCAG colour contrast |
| Uniqueness | 10 | `trip_id` unique, (`trip_id`, `stop_sequence`) unique |
| Schema / volume | 15 | required columns present, files not empty |
| Timeliness | 3 | the feed has started and still covers each of the next 7 days |

Blocking checks (115) fail the build. Plausibility checks that can have a legitimate explanation are set to
`level: warn` (18): they are reported, never blocking.

## Two feeds, two jobs

1. **Reference extract** (`data/reference/`, 7 MB, committed with its SHA-256): the 16 metro lines and 5 RER lines,
   every trip running from 1 to 3 December 2026, with their stops, stations, transfers, pathways and shapes
   (480 000 stop times). It is a valid GTFS feed on its own: the extract builder
   ([`gtfs_dq/subset.py`](gtfs_dq/subset.py)) keeps every row a kept row points to. The CI result on it is
   deterministic, so it gates the build.
2. **Latest live feed**: CI downloads the full 150 MB feed from the public Opendatasoft mirror of IDFM listed on
   [transport.data.gouv.fr](https://transport.data.gouv.fr/resources/80921) (the IDFM portal API requires an account),
   falls back to the data.gouv.fr stable link, and runs the same contracts, judged on the current date. The feed
   belongs to IDFM, so this job is `continue-on-error`: a red check there is a **finding**, not a broken build.

## Findings

On the reference extract (3 warnings, 0 failures):

- **RER A and B colours** - white text on the official red (`FF1400`) and blue (`3C91DC`) gives a contrast of 3.9 and
  3.4, under the WCAG AA level of 4.5 for normal text.
- **16 RER hops faster than 140 km/h** - e.g. Lognes → Torcy, 1.6 km in 27 s (216 km/h). The timetable is rounded to
  the minute, so short hops between two rounded times look impossibly fast.
- **Creil is outside Île-de-France** - the RER D terminus is in the Oise department, outside the regional bounding box.

On the full live feed (1 December 2026, 7 warnings, 1 failure):

- **2 on-demand trips (TàD Dimanche, Marne et Brie) last 7 hours** without being marked with a booking rule like the
  3 094 other on-demand trips, so they look like regular 7-hour bus trips (blocking rule `ST21`).
- 11 745 stop times where a bus serves the **same stop twice in a row** (loop lines such as 3705, 6201, 615).
- 390 525 bus hops of more than 100 m in **0 seconds** (times rounded to the minute).
- 317 routes whose colours fail the WCAG contrast check, 87 stops outside the regional box (TER and Transilien termini
  such as Beauvais or Laroche-Migennes), 36 transfers longer than 30 minutes, 8 shapes with a jump of more than 5 km.

The details and the reasoning behind every check are in
[`docs/TEST_CASES_EXPLAINED.md`](docs/TEST_CASES_EXPLAINED.md).

## Run it locally

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

pytest                                # 281 tests on the reference extract (about 45 s)
python -m gtfs_dq.run reference       # Soda contracts on the extract, exit code 1 on a blocking failure
python -m gtfs_dq.run live            # downloads the latest IDFM feed (150 MB) and checks it
python -m gtfs_dq.run report          # reports/index.html
```

To rebuild the extract from a full feed: `python -m gtfs_dq.subset <unzipped_feed_dir>`, then update
`data/reference/SHA256SUMS`.

## Project layout

```
contracts/                 one Soda data contract per GTFS file (133 checks)
data/reference/            reference extract (zip) + SHA256SUMS
gtfs_dq/
  extract.py               reference checksum, live download with fallback
  load.py                  GTFS zip -> DuckDB (raw VARCHAR tables + helper macros and views)
  soda_run.py              runs the contracts, one row per check
  subset.py                builds the reference extract from a full feed
  profile.py, report.py    key figures and HTML report
  run.py                   command line: reference | live | report
templates/report.html.j2   report template
tests/                     pytest suites
.github/workflows/         CI: tests -> reference + live -> report -> Pages
```

## Design choices

- **Everything is loaded as text.** A typed load would either crash on the first bad value or silently turn it into
  NULL. Keeping the raw strings lets each check count exactly how many values break the format.
- **Contracts, not scripts.** The rules live in versioned YAML that a data producer can read and agree to; the Python
  code only loads data, runs the contracts and reports.
- **Checks are tested like code.** Each defect injected into a copy of the reference must turn its own check red, and
  nothing else: a check that never fails is worthless.
- **Next step:** the IDFM real-time API (PRIM) to compare the timetable with actual departures. The API key will be
  stored as a GitHub secret, never in the repository.

---
Amine Admane · QA test automation portfolio · [amineadmane.fr](https://amineadmane.fr)
