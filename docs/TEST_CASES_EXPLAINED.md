# Test cases explained

This document explains every check and every test of the project, why it exists, and the problems met while
building it. Rule ids (`AG01`, `ST15`...) are the ones shown in the report.

- [1. How the pieces fit](#1-how-the-pieces-fit)
- [2. Soda contracts (133 checks)](#2-soda-contracts-133-checks)
- [3. pytest suites (282 tests)](#3-pytest-suites-279-tests)
- [4. Findings in the real data](#4-findings-in-the-real-data)
- [5. Problems met and how they were solved](#5-problems-met-and-how-they-were-solved)

---

## 1. How the pieces fit

```
GTFS zip ──> load.py ──> DuckDB file ──> soda_run.py ──> one result row per check ──> JSON ──> HTML report
             (raw VARCHAR tables        (verify_contract_locally,
              + macros + views)          one contract per GTFS file)
```

- **Raw text tables.** Every column is loaded as `VARCHAR`. A check such as "arrival_time is `H:MM:SS`" can then count
  the bad values instead of the load crashing on the first one.
- **Helper macros and views** created at load time, used by several checks:

  | Object | Purpose |
  |---|---|
  | `gtfs_seconds(t)` | `'25:10:00'` → 90 600 s; `NULL` when the text is not a valid GTFS time |
  | `haversine_m(lat1, lon1, lat2, lon2)` | distance in metres between two points |
  | `luminance(hex)`, `contrast_ratio(a, b)` | WCAG contrast between a route colour and its text colour |
  | `v_stop_times` | stop_times ordered by trip with times in seconds and the previous stop |
  | `v_hops` | one row per hop between two consecutive stops: run time, distance, route type |
  | `v_service_ids` | every service id declared in `calendar.txt` or `calendar_dates.txt` |
  | `v_service_days` | every (service, day) really operated: weekly pattern + added days − removed days |

- **Levels.** A check with `threshold: {level: warn}` is reported as a warning and never fails the run. All other
  checks are blocking: `python -m gtfs_dq.run` exits with code 1 if one fails.
- **Check date.** Timeliness checks compare the feed to a date passed as the Soda variable `check_date`:
  2026-12-01 for the reference extract, today (Paris time) for the live feed.

---

## 2. Soda contracts (133 checks)

Soda check types used: `schema`, `row_count`, `missing`, `invalid` (valid values, regex format, reference data),
`duplicate` (one or several columns), `failed_rows` (SQL expression or query) and `metric` (SQL query returning a
number).

### agency.txt - 10 checks

| Rule | Check | Why |
|---|---|---|
| AG00 | Required columns present (`schema`) | A consumer reads columns by name; a missing column breaks it |
| AG01, AG02 | `agency_id` filled and unique | Required when a feed has several agencies (IDFM has 65) |
| AG03 | `agency_name` filled | Shown to passengers |
| AG04, AG05 | `agency_url` filled, full http(s) URL | Required field, must be clickable |
| AG06 | `agency_timezone` is `Europe/Paris` | Every time in the feed is read in this zone |
| AG07 | `agency_fare_url` is a URL when given | Optional field, but must be valid if present |
| AG08 | At least one agency | Volume |
| AG09 | All agencies share one timezone (`metric` = 1) | GTFS rule: one feed, one timezone |

### routes.txt - 13 checks

| Rule | Check | Why |
|---|---|---|
| RO00 | Required columns present | Schema |
| RO01, RO02 | `route_id` filled, unique | Primary key |
| RO03, RO04 | `agency_id` filled, exists in `agency.txt` | Referential integrity |
| RO05, RO06 | `route_type` filled, a GTFS basic type (0-7, 11, 12) | A wrong type shows a bus as a metro |
| RO07, RO08 | `route_color`, `route_text_color` are 6-digit hex | Used directly as CSS colours by apps |
| RO09 | At least one route | Volume |
| RO10 | Short or long name filled | GTFS: at least one of them is required |
| RO11 *(warn)* | Every route has at least one trip | A route without trips is dead data |
| RO12 *(warn)* | WCAG AA contrast ≥ 4.5 between colour and text colour | Readability of line badges for passengers |

### trips.txt - 14 checks

| Rule | Check | Why |
|---|---|---|
| TR00 | Required columns present | Schema |
| TR01, TR02 | `route_id` filled, exists in `routes.txt` | Integrity |
| TR03 | `service_id` filled | Every trip needs a calendar |
| TR04, TR05 | `trip_id` filled, unique | Primary key |
| TR06 | `direction_id` is 0 or 1 | Enumeration |
| TR07 | `shape_id` exists in `shapes.txt` | Integrity (map drawing) |
| TR08, TR09 | `wheelchair_accessible`, `bikes_allowed` in 0/1/2 | Accessibility information |
| TR10 | At least one trip | Volume |
| TR11 | `service_id` declared in `calendar` or `calendar_dates` | Otherwise the trip never runs |
| TR12 | Every trip has at least 2 stop_times | A trip goes from somewhere to somewhere |
| TR13 *(warn)* | The service runs on at least one day | Declared but never operated |

### stop_times.txt - 22 checks (12.4 million rows in the full feed)

| Rule | Check | Why |
|---|---|---|
| ST00 | Required columns present | Schema |
| ST01, ST02 | `trip_id` filled, exists in `trips.txt` | Integrity |
| ST03 | `stop_id` exists in `stops.txt` | Integrity |
| ST04, ST05 | `stop_sequence` filled, non-negative integer | Order of the stops |
| ST06, ST07 | Arrival / departure are `H:MM:SS` (hours may exceed 24) | Format; `25:10:00` = 1:10 am the next day |
| ST08, ST09 | `pickup_type`, `drop_off_type` in 0-3 | Enumeration |
| ST10 | `timepoint` is 0 or 1 | Enumeration |
| ST11 | At least one stop_time | Volume |
| ST12 | (`trip_id`, `stop_sequence`) unique | Composite key |
| ST13 | Times given unless a pickup window is used | On-demand services use windows instead of times |
| ST14 | Departure not before arrival at the same stop | Consistency |
| ST15 | Times never go backwards along a trip | Consistency (uses `v_stop_times`) |
| ST16 *(warn)* | A trip never serves the same stop twice in a row | Usually a data error, sometimes a bus loop |
| ST17 | Trips stop at platforms, not at stations | GTFS: `location_type` 1 cannot be served |
| ST18 *(warn)* | Metro hop ≤ 80 km/h | Paris metro trains do not exceed 80 km/h |
| ST19 *(warn)* | RER / train hop ≤ 140 km/h | RER rolling stock tops out around 140 km/h |
| ST20 *(warn)* | No distance > 100 m covered in 0 s | Symptom of times rounded to the minute |
| ST21 | No scheduled trip longer than 6 h (on-demand excluded) | Catches a wrong day offset (e.g. `08:00` vs `32:00`) |

### stops.txt - 19 checks

| Rule | Check | Why |
|---|---|---|
| SP00 | Required columns present | Schema |
| SP01, SP02 | `stop_id` filled, unique | Primary key |
| SP03 | `stop_name` filled for stops, stations, entrances (`filter`) | Required for location types 0-2 only |
| SP04 | No leading/trailing spaces in names | Search and display |
| SP05-SP08 | Latitude / longitude filled (types 0-2) and decimal | Position on the map |
| SP09 | `location_type` in 0-4 | Enumeration |
| SP10 | `parent_station` exists in `stops.txt` | Self-referencing integrity |
| SP11 | `wheelchair_boarding` in 0/1/2 | Accessibility |
| SP12 | At least one stop | Volume |
| SP13 *(warn)* | Coordinates inside the Île-de-France box | Catches swapped lat/lon or stops at (0, 0) |
| SP14 | A station has no parent | GTFS hierarchy |
| SP15 | Entrances, nodes, boarding areas have a parent | GTFS hierarchy |
| SP16 | The parent of a stop/entrance/node is a station | GTFS hierarchy |
| SP17 *(warn)* | A platform is less than 1 km from its station | A misplaced platform |
| SP18 *(warn)* | Every station has at least one child | Empty station |

### calendar.txt - 17 checks

| Rule | Check | Why |
|---|---|---|
| CA00 | Required columns present | Schema |
| CA01, CA02 | `service_id` filled, unique | Primary key |
| CA03a-g | Monday..Sunday flags are 0 or 1 (one check per day) | Enumeration |
| CA04, CA05 | Start / end are real `YYYYMMDD` dates (month 01-12, day 01-31) | Format |
| CA06 | `end_date` not before `start_date` | Consistency |
| CA07 *(warn)* | A pattern runs at least one weekday (or has added days) | A pattern that never runs |
| CA08 | The feed covers at least the next 7 days | **Timeliness**: an outdated feed shows no departures |
| CA09 | Every day of the next 7 days has service | A hole in the calendar = an empty day in apps |
| CA10 | The feed has already started on the check date | A future-only feed is not usable today |

### calendar_dates.txt - 7 checks

| Rule | Check | Why |
|---|---|---|
| CD00 | Required columns present | Schema |
| CD01 | `service_id` filled | Key |
| CD02 | `date` is a real `YYYYMMDD` date | Format |
| CD03, CD04 | `exception_type` filled, 1 or 2 | 1 = added, 2 = removed |
| CD05 | (`service_id`, `date`) unique | Composite key |
| CD06 *(warn)* | A removal targets a day the pattern really runs | Removing a day that never runs is useless |

### transfers.txt - 9 checks

| Rule | Check | Why |
|---|---|---|
| TF00 | Required columns present | Schema |
| TF01, TF02 | From / to stops exist | Integrity |
| TF03 | `transfer_type` in 0-5 | Enumeration |
| TF04 | `min_transfer_time` is a whole number of seconds | Format |
| TF05 | (from, to) unique | Composite key |
| TF06 | `min_transfer_time` given when `transfer_type` = 2 | GTFS conditional requirement |
| TF07 *(warn)* | Transfer time ≤ 30 min | Plausibility |
| TF08 *(warn)* | Implied walking speed ≤ 2 m/s | A 1 km transfer in 60 s is not possible on foot |

### pathways.txt - 13 checks

| Rule | Check | Why |
|---|---|---|
| PW00 | Required columns present | Schema |
| PW01, PW02 | `pathway_id` filled, unique | Primary key |
| PW03, PW04 | Both ends exist in `stops.txt` | Integrity |
| PW05 | `pathway_mode` in 1-7 (walkway, stairs, escalator...) | Enumeration |
| PW06 | `is_bidirectional` is 0 or 1 | Enumeration |
| PW07, PW08 | `length` ≥ 0, `traversal_time` > 0 | Format |
| PW09 | A pathway links two different nodes | No loop |
| PW10 | No pathway ends at a station | GTFS: stations are not nodes of the graph |
| PW11 *(warn)* | Corridor walking speed 0.3-3 m/s | Plausibility |
| PW12 *(warn)* | Corridor ≤ 1 km | Plausibility |

### shapes.txt - 9 checks

| Rule | Check | Why |
|---|---|---|
| SH00 | Required columns present | Schema |
| SH01 | `shape_id` filled | Key |
| SH02, SH03 | Latitude / longitude are decimals in range | Format |
| SH04 | `shape_pt_sequence` non-negative integer | Order |
| SH05 | (`shape_id`, `shape_pt_sequence`) unique | Composite key |
| SH06 | Every shape has at least 2 points | A line needs two points |
| SH07 *(warn)* | Every shape is used by a trip | Dead data |
| SH08 *(warn)* | Consecutive points less than 5 km apart | A jump draws a straight line across the map |

---

## 3. pytest suites (282 tests)

### `test_reference_extract.py` - 51 tests: the file before any SQL

What any GTFS consumer checks when it receives a zip.

| Test | What it proves |
|---|---|
| `test_reference_zip_checksum_matches` | The committed extract is exactly the one the expected results were computed on |
| `test_reference_zip_fits_github_web_upload_limit` | < 25 MB, so it can be uploaded through the GitHub web interface |
| `test_files_are_at_the_root_of_the_archive` | GTFS requires files at the root, not in a folder |
| `test_required_file_present` ×5 | agency, routes, trips, stop_times, stops |
| `test_calendar_or_calendar_dates_present` | Conditional requirement of GTFS |
| `test_file_is_utf8_without_bom` ×10 | Encoding required by GTFS; a BOM corrupts the first column name |
| `test_header_has_required_columns` ×10 | Required columns of each file |
| `test_header_columns_are_unique_and_trimmed` ×10 | `" stop_id"` or a duplicated column breaks readers |
| `test_every_row_has_as_many_fields_as_the_header` ×10 | No ragged CSV row (unescaped comma in a name) |
| `test_extract_keeps_16_metro_and_5_rer_lines` | The extract is the one described in the README |
| `test_feed_info_absence_is_reported` | `feed_info.txt` is only recommended; its absence is documented |

### `test_contracts.py` - 168 tests: the contracts, then one test per check

| Test | What it proves |
|---|---|
| `test_one_contract_per_checked_gtfs_file` | No GTFS file left without a contract |
| `test_contract_targets_its_own_table` ×10 | `routes.yml` checks `gtfs/main/routes`, not another table (copy-paste error) |
| `test_every_check_has_a_name_a_rule_and_a_dimension` ×10 | Every result is readable and can be grouped in the report |
| `test_rule_ids_are_unique_across_contracts` | A rule id points to one check only |
| `test_contract_declares_required_columns` ×10 | The schema check really covers the GTFS required columns |
| `test_contracts_run_without_errors` | No SQL error in any check |
| `test_no_blocking_failure_on_reference` | The extract passes every blocking check |
| `test_only_documented_warnings_on_reference` | Exactly 3 warnings with their exact counts (2, 16, 4): a new warning or a changed count is noticed |
| `test_soda_check_on_reference[<rule>]` ×133 | One test per Soda check, so the pytest report lists each rule by name |

### `test_anomaly_injection.py` - 36 tests: does each check really catch its defect?

Each test copies the reference DuckDB file, plants **one** defect with SQL, runs the contract of that file, and asserts:
the expected checks change outcome **and every other check of the contract keeps its reference outcome**. This proves
both that the check catches the defect and that it does not fire on something else.

| Case | Defect planted | Expected |
|---|---|---|
| agency_name_missing | `agency_name` set to NULL | AG03 failed |
| two_timezones | one agency in `Europe/London` | AG06, AG09 failed |
| route_with_unknown_agency | route 14 → agency `IDFM:GHOST` | RO04 failed |
| route_type_out_of_range | route 7B → type 99 | RO06 failed |
| route_color_not_hex | route 1 → `yellow` | RO07 failed |
| unreadable_line_colour | route 9 → white on yellow | RO12 warn, 3 routes (A, B and 9) |
| route_without_name | both names of 3B removed | RO10 failed |
| duplicate_trip_id | a trip inserted twice | TR05 failed |
| trip_with_undeclared_service | service `IDFM:NOPE` | TR11 failed + TR13 warn |
| trip_with_unknown_shape | shape `IDFM:NOSHAPE` | TR07 failed |
| trip_with_one_stop | all stops but one deleted | TR12 failed |
| time_not_a_clock_time | arrival `25:61:00` | ST06 failed |
| departure_before_arrival | departure = arrival − 30 s | ST14 failed |
| time_goes_backwards | a stop at `00:00:01` in the middle of a trip | ST15 failed + ST21 (trip now longer than 6 h) |
| missing_time | arrival set to NULL | ST13 failed |
| stop_unknown | stop `IDFM:GHOST` | ST03 failed |
| duplicate_stop_sequence | a stop_time inserted twice | ST12 failed, ST15 failed, ST16 warn |
| trip_stops_at_a_station | stop replaced by a station | ST17 failed + ST18 warn (the station is far away) |
| metro_too_fast | a metro hop in 5 s | ST18 warn |
| station_with_parent | a station given a parent | SP14 failed + SP17 warn |
| orphan_parent_station | parent `IDFM:GHOST` | SP10 failed |
| entrance_without_parent | entrance parent removed | SP15 failed |
| stop_in_the_atlantic | stop moved to 47.0, −5.0 | SP13 warn (5 = 4 + 1), SP17 warn |
| calendar_ends_before_start | end date 2026-11-01 | CA06 failed |
| calendar_bad_date | start date `20261332` | CA04 failed + CA06 (text comparison) |
| exception_type_3 | exception type 3 | CD04 failed |
| duplicate_exception | an exception inserted twice | CD05 failed |
| transfer_type2_without_time | `min_transfer_time` removed | TF06 failed |
| transfer_to_unknown_stop | to stop `IDFM:GHOST` | TF02 failed |
| pathway_loop | to stop = from stop | PW09 failed |
| pathway_bad_mode | mode 9 | PW05 failed |
| shape_with_one_point | new shape with 1 point | SH06 failed + SH07 warn |
| duplicate_shape_point | a point inserted twice | SH05 failed |
| `test_feed_too_old_breaks_timeliness` | same data judged on 2026-12-28 | CA08, CA09 failed |
| `test_feed_not_started_yet_breaks_timeliness` | judged on 2026-11-01 | CA10 failed |
| `test_missing_required_column_breaks_the_schema_check` | `agency_url` column dropped | AG00 failed |

### `test_helpers_sql.py` - 15 tests: the macros and views the checks rely on

| Test | What it proves |
|---|---|
| `test_gtfs_seconds` ×8 | `5:30:00`, `25:10:00` and `32:00:00` are valid; `25:61:00`, `8h15` and NULL give NULL |
| `test_haversine_chatelet_to_gare_de_lyon` | Distance about 2.4 km, as on a map |
| `test_contrast_ratio` ×3 | Black/white = 21, same colour = 1, metro 1 (black on yellow) = 12.62 |
| `test_service_days_apply_weekdays_additions_and_removals` | Weekly pattern, a removed Wednesday and an added Saturday give the right 5 days |
| `test_v_stop_times_links_each_stop_to_the_previous_one` | Previous stop, times in seconds, hop of 120 s and about 1.35 km |
| `test_missing_optional_file_gives_an_empty_table` | A feed without `pathways.txt` still loads |

### `test_extract_and_subset.py` - 10 tests: getting the feed

| Test | What it proves |
|---|---|
| `test_parse_export_csv_returns_the_gtfs_url` | Reads the real IDFM export (BOM, `;`) |
| `test_parse_export_csv_without_gtfs_row_raises` | Clear error if IDFM changes the dataset |
| `test_latest_gtfs_url_reads_the_csv_export` | URL lookup with a fake HTTP session (no network in tests) |
| `test_empty_csv_export_falls_back_to_the_records_api` | If the CSV export is empty, the JSON records API is used |
| `test_both_lookups_failing_falls_back_to_the_last_known_url` | If both fail, the last known URL is used with a warning in the log |
| `test_export_with_capitalised_header_and_comma_separator` | The parser does not depend on header case or separator |
| `test_a_modified_reference_zip_is_refused` | A changed extract is detected by its SHA-256 |
| `test_subset_of_the_reference_is_the_reference` | The extract is closed and reproducible: rebuilt from itself, every file is byte-for-byte identical |
| `test_subset_keeps_only_metro_rer_and_the_service_window` | On a hand-made feed: Transilien and bus dropped, January trip dropped, station and entrance of a used platform kept |
| `test_reference_paths_are_consistent` | Configuration and checksum file agree |

### `test_report.py` - 2 tests

| Test | What it proves |
|---|---|
| `test_reference_run_writes_results_and_succeeds` | `run reference` exits 0, the JSON has every check and the line profile, the HTML shows the findings |
| `test_report_by_dimension_counts_every_check` | Report aggregation in the fixed dimension order |

---

## 4. Findings in the real data

### Reference extract (metro + RER, 1-3 December 2026): 130 passed, 3 warnings, 0 failed

| Rule | Value | Explanation |
|---|---:|---|
| RO12 | 2 | RER A (`FF1400`, contrast 3.92) and RER B (`3C91DC`, 3.35) with white text are below WCAG AA (4.5). They pass the large-text level (3), which is what line badges usually are. |
| ST19 | 16 | RER hops faster than 140 km/h. Worst: Lognes → Torcy on RER A, 1 621 m in 27 s = 216 km/h. Times are published to the minute; between two rounded times a short hop looks impossible. Also Massy-Palaiseau → Palaiseau (RER B), Noisy-Champs → Noisiel. |
| SP13 | 4 | The 4 stops of Creil (platform, station, entrance), terminus of RER D, are in the Oise department, outside the Île-de-France box. Expected: the network crosses the regional border. |

### Full live feed (1 December 2026, 547 846 trips, 12.4 million stop times): 125 passed, 7 warnings, 1 failed

| Rule | Value | Explanation |
|---|---:|---|
| ST21 **failed** | 2 | Two "TàD Dimanche" trips (on-demand bus, agency Marne et Brie) last 7.2 h and 7.5 h. The other 3 094 on-demand trips carry a `pickup_booking_rule_id`; these two do not, so nothing tells a consumer they are on-demand. |
| ST16 | 11 745 | Stop served twice in a row, all on buses (top lines 3705, 6201, 615): loop lines and regulation stops at the terminus. |
| ST20 | 390 525 | Bus hops of more than 100 m in 0 seconds: consecutive stops sharing the same rounded minute. |
| RO12 | 317 | Routes with a colour contrast under 4.5, mostly buses; among rail and tram: T6, T9, T14, Orlyval, CDGVAL, RER A, B and Transilien N. |
| SP13 | 87 | Stops outside the box: TER and Transilien termini (Beauvais, Joigny, Laroche-Migennes...). |
| ST19 | 33 | Same minute-rounding effect on the whole rail network. |
| TF07 | 36 | Transfers from 31 min to 1 h 32 (1 897 s to 5 507 s). |
| SH08 | 8 | Shapes with a jump of more than 5 km between two points. |

Observation outside the contracts: IDFM does not publish `feed_info.txt` (only recommended by GTFS), so the feed's
validity period and version are not declared; the timeliness checks therefore compute them from the calendars.

---

## 5. Problems met and how they were solved

| # | Problem | Solution |
|---|---|---|
| 1 | The full feed is 149 MB zipped and `stop_times.txt` alone is 998 MB: impossible to commit, over the 25 MB web upload limit. | A **reference extract** of 7 MB: metro + RER, trips running from 1 to 3 December. Built so that every foreign key points to a kept row (stations and entrances of the used platforms are kept, so pathways stay complete). A test proves it: rebuilding the extract from itself keeps every row. The zip is written with a fixed timestamp and sorted rows, so the same input always gives the same SHA-256 (see #12). |
| 2 | The IDFM file id changes with each publication (3 times a day): a hard-coded download URL would break within hours. | CI first downloads the dataset export (a small CSV `filename;url`), then the file it points to. The parser handles the UTF-8 BOM and the `;` separator; it is unit-tested on the real export with a fake HTTP session. |
| 3 | Soda refused a contract: `Duplicate identity routes.yml/failed_rows`. | Two checks of the same type in one contract need a `qualifier`. Every `failed_rows` and `metric` check got one. |
| 4 | The contrast check failed with `Scalar Function with name from_base does not exist`. | DuckDB converts hex with `cast('0x' \|\| 'FF' as integer)`. The WCAG formula became the macros `luminance()` and `contrast_ratio()`, created at load time and stored in the DuckDB file, so the contract is a 6-line query and the formula is unit-tested. |
| 5 | Soda Core tried to send usage traces to `collect.soda.io` at every run. | `SODA_CORE_TELEMETRY_ENABLED=false`, set in the code and in the workflow. |
| 6 | On the full feed, "trip longer than 6 hours" flagged on-demand services (pickup windows of a whole afternoon). | On-demand trips are identified by their `pickup_booking_rule_id` and excluded. Two trips remained: they are on-demand but not marked, which is the real finding. |
| 7 | "Same stop twice in a row" failed 11 745 times on the full feed. | Looking at the rows showed bus loop lines and terminus regulation stops: not always an error. The check became a warning, with the explanation in the report. |
| 8 | Speed checks flagged hundreds of RER and bus hops. | Times are rounded to the minute. Speed limits were set per mode (80 km/h metro, 140 km/h RER) and these checks are warnings: they show a real limit of the data, not a broken feed. |
| 9 | Some injected defects turned other checks red too (a departure at `00:00:01` also made the trip "longer than 6 hours"). | Defects were made smaller (departure = arrival − 30 s) to stay isolated, and when a second check is a legitimate consequence (a duplicated stop_time also breaks the time order), it is listed explicitly in the expected outcomes. The test fails on any **unexpected** change. |
| 10 | A feed without an optional file (`pathways.txt`) made contracts crash on a missing table. | The loader creates an empty table with the required columns; the file-presence test reports the gap, the contracts still run. |
| 11 | The bounding-box check warned on 4 stops of the reference. | They are Creil, terminus of RER D in the Oise. Kept as a documented warning: the rule is right, the network crosses the border. |
| 12 | Rebuilding the extract from the same full feed gave a different SHA-256 each time. | DuckDB reads and writes in parallel, so the row order changed between runs. Every file is now written with `order by all`. The test `test_subset_of_the_reference_is_the_reference` rebuilds the extract from itself and asserts every file is byte-for-byte the committed one. |
| 13 | First CI run: that reproducibility test passed on my machine and failed on GitHub. | The test compared the SHA-256 of the whole zip. The compressed bytes depend on the zlib build (zlib-ng locally, classic zlib on the runner) even when the content is identical. The test now compares the files after decompression; the SHA-256 of the committed zip is still checked to detect any change to the extract. |
| 14 | First CI run of the live job: `LookupError: no GTFS URL in the dataset export (0 rows)`. The CSV export called by CI came back without rows, although the same export from the portal's web page did contain the URL. | The lookup now has three levels: CSV export (tolerant on header case and separator), then the JSON records API (the file URL is searched anywhere in the answer), then the last URL known to work, with a warning in the log. The download also checks that the answer is really a zip. Each level has its own unit test with a fake HTTP session. |
