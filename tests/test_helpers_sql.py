"""Unit tests of the SQL helpers created at load time. Several Soda checks
rely on them, so a wrong macro would silently make those checks lie."""
from __future__ import annotations

import duckdb
import pytest

from gtfs_dq import load


@pytest.fixture
def con(reference_db):
    c = duckdb.connect(str(reference_db), read_only=True)
    yield c
    c.close()


@pytest.mark.parametrize("text, seconds", [
    ("00:00:00", 0),
    ("5:30:00", 19800),          # one-digit hour is allowed by GTFS
    ("08:15:30", 29730),
    ("25:10:00", 90600),         # after midnight, same service day
    ("32:00:00", 115200),
    ("25:61:00", None),          # minutes > 59
    ("8h15", None),
    (None, None),
])
def test_gtfs_seconds(con, text, seconds):
    assert con.execute("select gtfs_seconds(?)", [text]).fetchone()[0] == seconds


def test_haversine_chatelet_to_gare_de_lyon(con):
    # about 2.4 km as the crow flies
    d = con.execute("select haversine_m(48.8584, 2.3470, 48.8443, 2.3730)").fetchone()[0]
    assert 2300 < d < 2500


@pytest.mark.parametrize("a, b, ratio", [
    ("000000", "FFFFFF", 21.0),
    ("FFFFFF", "FFFFFF", 1.0),
    ("FFBE00", "000000", 12.62),  # metro 1: black on yellow
])
def test_contrast_ratio(con, a, b, ratio):
    assert con.execute("select contrast_ratio(?, ?)", [a, b]).fetchone()[0] == pytest.approx(ratio, abs=0.01)


def _tiny_feed(tmp_path, calendar: str, calendar_dates: str):
    files = {
        "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\nA,Test,https://x.fr,Europe/Paris\n",
        "routes.txt": "route_id,agency_id,route_short_name,route_type\nR,A,1,1\n",
        "trips.txt": "route_id,service_id,trip_id\nR,S,T\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                          "T,08:00:00,08:00:00,P1,0\nT,08:02:00,08:02:30,P2,1\n",
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nP1,One,48.85,2.35\nP2,Two,48.86,2.36\n",
        "calendar.txt": calendar,
        "calendar_dates.txt": calendar_dates,
    }
    for name, body in files.items():
        (tmp_path / name).write_text(body, encoding="utf-8")
    db = tmp_path / "tiny.duckdb"
    load.load_feed(tmp_path, db)
    return duckdb.connect(str(db), read_only=True)


def test_service_days_apply_weekdays_additions_and_removals(tmp_path):
    con = _tiny_feed(
        tmp_path,
        # weekdays only, Mon 30 Nov -> Sun 6 Dec 2026
        "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
        "S,1,1,1,1,1,0,0,20261130,20261206\n",
        # Wednesday removed, Saturday added
        "service_id,date,exception_type\nS,20261202,2\nS,20261205,1\n",
    )
    days = [str(d) for (d,) in con.execute("select day from v_service_days order by day").fetchall()]
    assert days == ["2026-11-30", "2026-12-01", "2026-12-03", "2026-12-04", "2026-12-05"]


def test_v_stop_times_links_each_stop_to_the_previous_one(tmp_path):
    con = _tiny_feed(
        tmp_path,
        "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
        "S,1,1,1,1,1,1,1,20261201,20261231\n",
        "service_id,date,exception_type\n",
    )
    rows = con.execute("select seq, prev_stop_id, prev_dep_s, arr_s, n_stops from v_stop_times order by seq").fetchall()
    assert rows == [(0, None, None, 28800, 2), (1, "P1", 28800, 28920, 2)]
    run_s, dist_m = con.execute("select run_s, dist_m from v_hops").fetchone()
    assert run_s == 120 and 1300 < dist_m < 1400


def test_missing_optional_file_gives_an_empty_table(tmp_path):
    con = _tiny_feed(
        tmp_path,
        "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
        "S,1,1,1,1,1,1,1,20261201,20261231\n",
        "service_id,date,exception_type\n",
    )
    assert con.execute("select count(*) from pathways").fetchone()[0] == 0
