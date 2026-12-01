"""Mutation testing applied to data: damage a copy of the reference, one defect
at a time, and prove that the intended Soda check (and only the expected
ones) turns red. A check that never fails on a broken feed is worthless.
"""
from __future__ import annotations

import duckdb
import pytest

from gtfs_dq import config, soda_run

from .conftest import REFERENCE_CHECK_DATE
from .test_contracts import EXPECTED_WARNINGS

FIRST_TRIP = "(select min(trip_id) from trips)"
FIRST_ENTRANCE = "(select min(stop_id) from stops where location_type = '2')"
FIRST_PLATFORM = "(select min(stop_id) from stops where location_type = '0')"
METRO_TRIP = ("(select min(t.trip_id) from trips t join routes r using (route_id) "
              "where r.route_type = '1')")

# id, contract, SQL that injects the defect, expected outcomes that differ from the reference
CASES = [
    ("agency_name_missing", "agency",
     ["update agency set agency_name = null where agency_id = 'IDFM:71'"],
     {"AG03": "failed"}),
    ("two_timezones", "agency",
     ["update agency set agency_timezone = 'Europe/London' where agency_id = 'IDFM:71'"],
     {"AG06": "failed", "AG09": "failed"}),
    ("route_with_unknown_agency", "routes",
     ["update routes set agency_id = 'IDFM:GHOST' where route_short_name = '14'"],
     {"RO04": "failed"}),
    ("route_type_out_of_range", "routes",
     ["update routes set route_type = '99' where route_short_name = '7B'"],
     {"RO06": "failed"}),
    ("route_color_not_hex", "routes",
     ["update routes set route_color = 'yellow' where route_short_name = '1'"],
     {"RO07": "failed"}),
    ("unreadable_line_colour", "routes",
     ["update routes set route_color = 'FFFF00', route_text_color = 'FFFFFF' where route_short_name = '9'"],
     {"RO12": "warn:3"}),
    ("route_without_name", "routes",
     ["update routes set route_short_name = null, route_long_name = null where route_short_name = '3B'"],
     {"RO10": "failed"}),
    ("duplicate_trip_id", "trips",
     [f"insert into trips select * from trips where trip_id = {FIRST_TRIP}"],
     {"TR05": "failed"}),
    ("trip_with_undeclared_service", "trips",
     [f"update trips set service_id = 'IDFM:NOPE' where trip_id = {FIRST_TRIP}"],
     {"TR11": "failed", "TR13": "warn"}),
    ("trip_with_unknown_shape", "trips",
     [f"update trips set shape_id = 'IDFM:NOSHAPE' where trip_id = {FIRST_TRIP}"],
     {"TR07": "failed"}),
    ("trip_with_one_stop", "trips",
     [f"delete from stop_times where trip_id = {FIRST_TRIP} and try_cast(stop_sequence as int) > 0"],
     {"TR12": "failed"}),
    ("time_not_a_clock_time", "stop_times",
     [f"update stop_times set arrival_time = '25:61:00' where trip_id = {FIRST_TRIP} and stop_sequence = '1'"],
     {"ST06": "failed"}),
    ("departure_before_arrival", "stop_times",
     # departure = arrival - 30 s at one stop (gtfs_seconds is the loader's macro)
     [f"""update stop_times set departure_time = printf('%02d:%02d:%02d',
              (gtfs_seconds(arrival_time) - 30) // 3600, (gtfs_seconds(arrival_time) - 30) % 3600 // 60,
              (gtfs_seconds(arrival_time) - 30) % 60)
          where trip_id = {FIRST_TRIP} and stop_sequence = '1'"""],
     {"ST14": "failed"}),
    ("time_goes_backwards", "stop_times",
     [f"""update stop_times set arrival_time = '00:00:01', departure_time = '00:00:01'
          where trip_id = {FIRST_TRIP} and stop_sequence = '2'"""],
     {"ST15": "failed", "ST21": "failed"}),
    ("missing_time", "stop_times",
     [f"update stop_times set arrival_time = null where trip_id = {FIRST_TRIP} and stop_sequence = '1'"],
     {"ST13": "failed"}),
    ("stop_unknown", "stop_times",
     [f"update stop_times set stop_id = 'IDFM:GHOST' where trip_id = {FIRST_TRIP} and stop_sequence = '1'"],
     {"ST03": "failed"}),
    ("duplicate_stop_sequence", "stop_times",
     [f"insert into stop_times select * from stop_times where trip_id = {FIRST_TRIP} and stop_sequence = '1'"],
     {"ST12": "failed", "ST15": "failed", "ST16": "warn"}),
    ("trip_stops_at_a_station", "stop_times",
     [f"""update stop_times set stop_id = (select min(stop_id) from stops where location_type = '1')
          where trip_id = {FIRST_TRIP} and stop_sequence = '1'"""],
     {"ST17": "failed", "ST18": "warn"}),
    ("metro_too_fast", "stop_times",
     [f"""update stop_times set arrival_time = (select departure_time from stop_times
              where trip_id = {METRO_TRIP} and stop_sequence = '0')
          where trip_id = {METRO_TRIP} and stop_sequence = '1'""",
      f"""update stop_times set arrival_time = '04:00:00', departure_time = '04:00:00'
          where trip_id = {METRO_TRIP} and stop_sequence = '0'""",
      f"""update stop_times set arrival_time = '04:00:05', departure_time = '04:00:05'
          where trip_id = {METRO_TRIP} and stop_sequence = '1'"""],
     {"ST18": "warn"}),
    ("station_with_parent", "stops",
     ["""update stops set parent_station = (select min(stop_id) from stops where location_type = '1')
         where stop_id = (select max(stop_id) from stops where location_type = '1')"""],
     {"SP14": "failed", "SP17": "warn"}),
    ("orphan_parent_station", "stops",
     [f"update stops set parent_station = 'IDFM:GHOST' where stop_id = {FIRST_ENTRANCE}"],
     {"SP10": "failed"}),
    ("entrance_without_parent", "stops",
     [f"update stops set parent_station = null where stop_id = {FIRST_ENTRANCE}"],
     {"SP15": "failed"}),
    ("stop_in_the_atlantic", "stops",
     [f"update stops set stop_lat = '47.0', stop_lon = '-5.0' where stop_id = {FIRST_PLATFORM}"],
     {"SP13": "warn:5", "SP17": "warn"}),
    ("calendar_ends_before_start", "calendar",
     ["update calendar set end_date = '20261101' where service_id = (select min(service_id) from calendar)"],
     {"CA06": "failed"}),
    ("calendar_bad_date", "calendar",
     ["update calendar set start_date = '20261332' where service_id = (select min(service_id) from calendar)"],
     {"CA04": "failed", "CA06": "failed"}),
    ("exception_type_3", "calendar_dates",
     ["update calendar_dates set exception_type = '3' where rowid = (select min(rowid) from calendar_dates)"],
     {"CD04": "failed"}),
    ("duplicate_exception", "calendar_dates",
     ["insert into calendar_dates select * from calendar_dates where rowid = (select min(rowid) from calendar_dates)"],
     {"CD05": "failed"}),
    ("transfer_type2_without_time", "transfers",
     ["update transfers set min_transfer_time = null where rowid = (select min(rowid) from transfers)"],
     {"TF06": "failed"}),
    ("transfer_to_unknown_stop", "transfers",
     ["update transfers set to_stop_id = 'IDFM:GHOST' where rowid = (select min(rowid) from transfers)"],
     {"TF02": "failed"}),
    ("pathway_loop", "pathways",
     ["update pathways set to_stop_id = from_stop_id where rowid = (select min(rowid) from pathways)"],
     {"PW09": "failed"}),
    ("pathway_bad_mode", "pathways",
     ["update pathways set pathway_mode = '9' where rowid = (select min(rowid) from pathways)"],
     {"PW05": "failed"}),
    ("shape_with_one_point", "shapes",
     ["insert into shapes (shape_id, shape_pt_lat, shape_pt_lon, shape_pt_sequence) "
      "values ('IDFM:LONELY', '48.85', '2.35', '0')"],
     {"SH06": "failed", "SH07": "warn"}),
    ("duplicate_shape_point", "shapes",
     ["insert into shapes select * from shapes where rowid = (select min(rowid) from shapes)"],
     {"SH05": "failed"}),
]


def _outcomes(db, contract: str, check_date: str = REFERENCE_CHECK_DATE) -> dict[str, tuple[str, float]]:
    rows, errors = soda_run.verify(db, check_date, [config.CONTRACTS_DIR / f"{contract}.yml"])
    assert errors == []
    return {r.rule: (r.outcome, r.value) for r in rows}


def _baseline(rule: str) -> str:
    return "warn" if rule in EXPECTED_WARNINGS else "passed"


@pytest.mark.parametrize("case_id, contract, sql, expected", CASES, ids=[c[0] for c in CASES])
def test_injected_defect_is_caught(mutable_db, case_id, contract, sql, expected):
    con = duckdb.connect(str(mutable_db))
    for statement in sql:
        con.execute(statement)
    con.close()

    outcomes = _outcomes(mutable_db, contract)
    changed = {}
    for rule, (outcome, value) in outcomes.items():
        exp = expected.get(rule)
        if exp is None:
            assert outcome == _baseline(rule), f"{case_id}: unexpected {rule} -> {outcome} ({value})"
            continue
        want, _, count = exp.partition(":")
        assert outcome == want, f"{case_id}: {rule} -> {outcome} ({value}), expected {want}"
        if count:
            assert value == float(count)
        changed[rule] = outcome
    assert set(changed) == set(expected)


def test_feed_too_old_breaks_timeliness(reference_db):
    """Same data judged 4 weeks later: coverage of the next 7 days is no longer met."""
    outcomes = _outcomes(reference_db, "calendar", check_date="2026-12-28")
    assert outcomes["CA08"][0] == "failed"
    assert outcomes["CA09"][0] == "failed"


def test_feed_not_started_yet_breaks_timeliness(reference_db):
    outcomes = _outcomes(reference_db, "calendar", check_date="2026-11-01")
    assert outcomes["CA10"][0] == "failed"


def test_missing_required_column_breaks_the_schema_check(mutable_db):
    con = duckdb.connect(str(mutable_db))
    con.execute("alter table agency drop column agency_url")
    con.close()
    rows, _ = soda_run.verify(mutable_db, REFERENCE_CHECK_DATE, [config.CONTRACTS_DIR / "agency.yml"])
    by_rule = {r.rule: r.outcome for r in rows}
    assert by_rule["AG00"] == "failed"
