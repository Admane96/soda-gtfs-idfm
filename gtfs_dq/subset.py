"""Build the reference extract committed to the repository.

The full IDFM feed is about 150 MB zipped (12 million stop_times). The
reference keeps a consistent slice of it:

* routes: the 16 metro lines (route_type 1) and the 5 RER lines (agency RER);
* trips of those routes whose service runs on at least one day of the window;
* their stop_times and shapes;
* the stops they use, the parent stations of those stops and every other
  child of those stations (entrances, other platforms) so that pathways stay
  complete;
* calendar / calendar_dates rows of the kept services (whole rows);
* agencies, transfers and pathways restricted to kept ids;
* ticketing_deep_links (2 rows, referenced by agency.txt).

Every foreign key of the extract therefore points to a kept row: the extract
is a valid GTFS feed in itself, which is what the reference checks expect.

Usage:  python -m gtfs_dq.subset <unzipped_full_feed_dir> [<out.zip>]
"""
from __future__ import annotations

import sys
import tempfile
import zipfile
from pathlib import Path

import duckdb

from gtfs_dq import config

KEPT_FILES = [
    "agency", "routes", "trips", "stop_times", "stops", "calendar", "calendar_dates",
    "transfers", "pathways", "shapes", "ticketing_deep_links",
]

ACTIVE_SERVICES_SQL = """
with days as (
    select strftime(d, '%Y%m%d') as ds, isodow(d) as dow
    from range(date '{first}', date '{last}' + interval 1 day, interval 1 day) t(d)
),
base as (
    select c.service_id, days.ds
    from calendar c join days on days.ds between c.start_date and c.end_date
    where (case days.dow when 1 then monday when 2 then tuesday when 3 then wednesday
           when 4 then thursday when 5 then friday when 6 then saturday else sunday end) = '1'
),
added as (
    select service_id, date as ds from calendar_dates
    where exception_type = '1' and date in (select ds from days)
),
removed as (
    select service_id, date as ds from calendar_dates where exception_type = '2'
)
select distinct service_id from (
    (select * from base union select * from added) except select * from removed
)
"""


def _read(con: duckdb.DuckDBPyConnection, feed_dir: Path, name: str) -> bool:
    path = feed_dir / f"{name}.txt"
    if not path.exists():
        return False
    con.execute(
        f"create or replace table {name} as select * from "
        f"read_csv(?, all_varchar = true, header = true, quote = '\"', escape = '\"')",
        [str(path)],
    )
    return True


def build_subset(feed_dir: Path, out_zip: Path,
                 first_day: str = config.REFERENCE_FIRST_DAY,
                 last_day: str = config.REFERENCE_LAST_DAY) -> dict[str, int]:
    """Write the extract to ``out_zip`` and return the row count of each file."""
    con = duckdb.connect()
    present = {name for name in KEPT_FILES if _read(con, feed_dir, name)}

    con.execute("""
        create table k_routes as select * from routes
        where route_type = '1' or (route_type = '2' and agency_id = 'IDFM:71')
    """)
    con.execute(f"create table k_services as {ACTIVE_SERVICES_SQL.format(first=first_day, last=last_day)}")
    con.execute("""
        create table k_trips as select t.* from trips t
        where route_id in (select route_id from k_routes)
          and service_id in (select service_id from k_services)
    """)
    con.execute("create table k_stop_times as select * from stop_times where trip_id in (select trip_id from k_trips)")
    con.execute("""
        create table k_stops as
        with used as (select distinct stop_id from k_stop_times),
        parents as (select distinct parent_station as stop_id from stops
                    where stop_id in (select stop_id from used) and parent_station is not null)
        select * from stops
        where stop_id in (select stop_id from used)
           or stop_id in (select stop_id from parents)
           or parent_station in (select stop_id from parents)
    """)
    out = {
        "agency": "select * from agency where agency_id in (select agency_id from k_routes)",
        "routes": "select * from k_routes",
        "trips": "select * from k_trips",
        "stop_times": "select * from k_stop_times",
        "stops": "select * from k_stops",
        "calendar": "select * from calendar where service_id in (select service_id from k_trips)",
        "calendar_dates": "select * from calendar_dates where service_id in (select service_id from k_trips)",
        "transfers": """select * from transfers where from_stop_id in (select stop_id from k_stops)
                        and to_stop_id in (select stop_id from k_stops)""",
        "pathways": """select * from pathways where from_stop_id in (select stop_id from k_stops)
                       and to_stop_id in (select stop_id from k_stops)""",
        "shapes": "select * from shapes where shape_id in (select shape_id from k_trips)",
        "ticketing_deep_links": "select * from ticketing_deep_links",
    }
    counts: dict[str, int] = {}
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(
        out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as zf:
        for name, query in out.items():
            if name not in present:
                continue
            target = Path(tmp) / f"{name}.txt"
            # "order by all": DuckDB reads and writes in parallel, so without an
            # explicit order two runs could write the rows in a different order
            con.execute(f"copy (select * from ({query}) order by all) to '{target}' (header, delimiter ',')")
            counts[name] = con.execute(f"select count(*) from ({query})").fetchone()[0]
            # fixed timestamp => the zip is byte-for-byte reproducible
            info = zipfile.ZipInfo(f"{name}.txt", date_time=(2026, 12, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, target.read_bytes())
    return counts


if __name__ == "__main__":
    src = Path(sys.argv[1])
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else config.REFERENCE_ZIP
    for table, n in build_subset(src, dest).items():
        print(f"{table:22s} {n:>9,d}")
    print(f"written {dest} ({dest.stat().st_size / 1e6:.1f} MB)")
