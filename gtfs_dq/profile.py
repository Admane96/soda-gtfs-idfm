"""Key figures of a loaded feed, shown at the top of the report."""
from __future__ import annotations

from pathlib import Path

import duckdb

from gtfs_dq import spec


def feed_profile(db_path: Path, check_date: str) -> dict:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        counts = {t: con.execute(f"select count(*) from {t}").fetchone()[0] for t in spec.CHECKED_TABLES}
        first_day, last_day = con.execute("select min(day), max(day) from v_service_days").fetchone()
        by_mode = con.execute("""
            select r.route_type, count(distinct r.route_id), count(t.trip_id)
            from routes r left join trips t using (route_id)
            group by 1 order by 1
        """).fetchall()
        lines = con.execute(f"""
            with day_trips as (
                select t.route_id, t.trip_id from trips t
                where t.service_id in (select service_id from v_service_days
                                       where day = date '{check_date}')
            ),
            bounds as (
                select dt.route_id, count(distinct dt.trip_id) as trips,
                       min(v.dep_s) as first_s, max(v.arr_s) as last_s
                from day_trips dt join v_stop_times v using (trip_id)
                group by 1
            )
            select r.route_short_name, r.route_type, r.route_color, r.route_text_color,
                   coalesce(b.trips, 0), b.first_s, b.last_s
            from routes r left join bounds b using (route_id)
            where r.route_type in ('0', '1', '2')
            order by r.route_type desc, length(r.route_short_name), r.route_short_name
            limit 60
        """).fetchall()
    finally:
        con.close()

    def hhmm(s):
        return None if s is None else f"{s // 3600:02d}:{s % 3600 // 60:02d}"

    return {
        "rows": counts,
        "first_day": str(first_day) if first_day else None,
        "last_day": str(last_day) if last_day else None,
        "modes": [
            {"route_type": rt, "mode": spec.ROUTE_TYPES.get(rt, rt), "routes": n_routes, "trips": n_trips}
            for rt, n_routes, n_trips in by_mode
        ],
        "lines": [
            {"name": n, "route_type": rt, "color": c or "777777", "text_color": tc or "FFFFFF",
             "trips": trips, "first": hhmm(f), "last": hhmm(la)}
            for n, rt, c, tc, trips, f, la in lines
        ],
    }
