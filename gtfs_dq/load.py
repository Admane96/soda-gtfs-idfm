"""Load a GTFS zip into a DuckDB file that Soda checks.

Every column is loaded as VARCHAR on purpose: a type cast at load time would
either fail on the first bad value or silently turn it into NULL. Keeping the
raw text lets the Soda contracts report *how many* values break the format.

On top of the raw tables, a few helper views prepare what several checks need
(times in seconds, distance between consecutive stops, active service days).
"""
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import duckdb

from gtfs_dq import config, spec

HELPER_SQL = """
-- 'H:MM:SS' or 'HH:MM:SS' (hours may exceed 24 for trips after midnight) -> seconds
create or replace macro gtfs_seconds(t) as
    case when regexp_full_match(t, '\\d{1,2}:[0-5]\\d:[0-5]\\d')
         then cast(split_part(t, ':', 1) as integer) * 3600
            + cast(split_part(t, ':', 2) as integer) * 60
            + cast(split_part(t, ':', 3) as integer)
    end;

-- great-circle distance in metres
create or replace macro haversine_m(lat1, lon1, lat2, lon2) as
    2 * 6371000 * asin(sqrt(
        pow(sin(radians(lat2 - lat1) / 2), 2)
        + cos(radians(lat1)) * cos(radians(lat2)) * pow(sin(radians(lon2 - lon1) / 2), 2)));

-- WCAG relative luminance of a 6-digit hex colour ('FFBE00' -> 0.58)
create or replace macro srgb_channel(hex2) as
    case when cast(('0x' || hex2) as integer) / 255 <= 0.03928
         then cast(('0x' || hex2) as integer) / 255 / 12.92
         else pow((cast(('0x' || hex2) as integer) / 255 + 0.055) / 1.055, 2.4) end;
create or replace macro luminance(hex) as
    0.2126 * srgb_channel(substr(hex, 1, 2))
  + 0.7152 * srgb_channel(substr(hex, 3, 2))
  + 0.0722 * srgb_channel(substr(hex, 5, 2));
create or replace macro contrast_ratio(hex_a, hex_b) as
    (greatest(luminance(hex_a), luminance(hex_b)) + 0.05)
  / (least(luminance(hex_a), luminance(hex_b)) + 0.05);

-- stop_times with times in seconds and the previous stop of the same trip
create or replace view v_stop_times as
select st.trip_id, st.stop_id,
       try_cast(st.stop_sequence as integer) as seq,
       gtfs_seconds(st.arrival_time) as arr_s,
       gtfs_seconds(st.departure_time) as dep_s,
       lag(st.stop_id) over w as prev_stop_id,
       lag(gtfs_seconds(st.departure_time)) over w as prev_dep_s,
       row_number() over w as pos,
       count(*) over (partition by st.trip_id) as n_stops
from stop_times st
window w as (partition by st.trip_id order by try_cast(st.stop_sequence as integer));

-- one row per hop between two consecutive stops, with distance and speed
create or replace view v_hops as
select h.trip_id, h.seq, r.route_short_name, r.route_type,
       h.prev_stop_id, h.stop_id,
       h.arr_s - h.prev_dep_s as run_s,
       haversine_m(try_cast(a.stop_lat as double), try_cast(a.stop_lon as double),
                   try_cast(b.stop_lat as double), try_cast(b.stop_lon as double)) as dist_m
from v_stop_times h
join trips t using (trip_id)
join routes r using (route_id)
join stops a on a.stop_id = h.prev_stop_id
join stops b on b.stop_id = h.stop_id
where h.prev_stop_id is not null;

-- every service id declared in calendar.txt or calendar_dates.txt
create or replace view v_service_ids as
select service_id from calendar
union
select service_id from calendar_dates;

-- every (service_id, day) on which a service really runs:
-- weekly pattern between start_date and end_date, plus added days, minus removed days
create or replace view v_service_days as
with weekly as (
    select c.service_id, cast(d.day as date) as day
    from calendar c,
         range(try_strptime(c.start_date, '%Y%m%d'),
               try_strptime(c.end_date, '%Y%m%d') + interval 1 day, interval 1 day) d(day)
    where (case isodow(d.day) when 1 then c.monday when 2 then c.tuesday when 3 then c.wednesday
           when 4 then c.thursday when 5 then c.friday when 6 then c.saturday
           else c.sunday end) = '1'
),
added as (
    select service_id, cast(try_strptime(date, '%Y%m%d') as date) as day
    from calendar_dates where exception_type = '1'
),
removed as (
    select service_id, cast(try_strptime(date, '%Y%m%d') as date) as day
    from calendar_dates where exception_type = '2'
)
select service_id, day from ((select * from weekly union select * from added) except select * from removed)
where day is not null;
"""


def extract_zip(zip_path: Path, dest: Path) -> list[str]:
    """Unzip the feed (files at the root of the archive) and return their names."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if n.endswith(".txt") and "/" not in n]
        for n in names:
            zf.extract(n, dest)
    return sorted(names)


def load_feed(feed_dir: Path, db_path: Path) -> dict[str, int]:
    """Create one raw table per GTFS file found and return the row counts."""
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    counts: dict[str, int] = {}
    try:
        for table, gfile in spec.FILES.items():
            path = feed_dir / gfile.name
            if path.exists():
                con.execute(
                    f"create table {table} as select * from read_csv(?, all_varchar = true, "
                    "header = true, quote = '\"', escape = '\"', encoding = 'utf-8')",
                    [str(path)],
                )
            else:
                # an empty table with the required columns keeps the views and
                # contracts runnable; the "file present" test reports the gap
                cols = ", ".join(f"{c} varchar" for c in gfile.required_columns + gfile.primary_key)
                cols = ", ".join(dict.fromkeys(cols.split(", ")))
                con.execute(f"create table {table} ({cols})")
            counts[table] = con.execute(f"select count(*) from {table}").fetchone()[0]
        for table, cols in (("stops", ("stop_lat", "stop_lon", "parent_station", "location_type")),
                            ("trips", ("shape_id", "direction_id"))):
            existing = {r[0] for r in con.execute(f"describe {table}").fetchall()}
            for c in cols:
                if c not in existing:
                    con.execute(f"alter table {table} add column {c} varchar")
        con.execute(HELPER_SQL)
    finally:
        con.close()
    return counts


def load_zip(zip_path: Path, label: str) -> tuple[Path, dict[str, int]]:
    feed_dir = config.WORK_DIR / f"feed_{label}"
    extract_zip(zip_path, feed_dir)
    db_path = config.duckdb_path(label)
    return db_path, load_feed(feed_dir, db_path)
