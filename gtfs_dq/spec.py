"""The part of the GTFS Schedule reference this project checks.

Source: https://gtfs.org/documentation/schedule/reference/
Only the files present in the IDFM feed are listed. ``required`` follows the
reference ("Required" presence); calendar.txt and calendar_dates.txt are
"Conditionally Required": at least one of them must exist.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class GtfsFile:
    name: str
    required: bool
    required_columns: tuple[str, ...]
    primary_key: tuple[str, ...] = ()
    optional_columns: tuple[str, ...] = field(default_factory=tuple)

    @property
    def table(self) -> str:
        return self.name.removesuffix(".txt")


FILES: dict[str, GtfsFile] = {
    f.table: f
    for f in [
        GtfsFile(
            "agency.txt", True,
            ("agency_name", "agency_url", "agency_timezone"),
            ("agency_id",),
            ("agency_id", "agency_lang", "agency_phone", "agency_fare_url", "agency_email"),
        ),
        GtfsFile(
            "routes.txt", True,
            ("route_id", "route_type"),
            ("route_id",),
            ("agency_id", "route_short_name", "route_long_name", "route_desc", "route_url",
             "route_color", "route_text_color", "route_sort_order"),
        ),
        GtfsFile(
            "trips.txt", True,
            ("route_id", "service_id", "trip_id"),
            ("trip_id",),
            ("trip_headsign", "trip_short_name", "direction_id", "block_id", "shape_id",
             "wheelchair_accessible", "bikes_allowed"),
        ),
        GtfsFile(
            "stop_times.txt", True,
            ("trip_id", "stop_sequence"),
            ("trip_id", "stop_sequence"),
            ("arrival_time", "departure_time", "stop_id", "stop_headsign", "pickup_type",
             "drop_off_type", "timepoint"),
        ),
        GtfsFile(
            "stops.txt", True,
            ("stop_id",),
            ("stop_id",),
            ("stop_code", "stop_name", "stop_desc", "stop_lat", "stop_lon", "zone_id",
             "stop_url", "location_type", "parent_station", "stop_timezone",
             "wheelchair_boarding", "level_id", "platform_code"),
        ),
        GtfsFile(
            "calendar.txt", False,
            ("service_id", "monday", "tuesday", "wednesday", "thursday", "friday",
             "saturday", "sunday", "start_date", "end_date"),
            ("service_id",),
        ),
        GtfsFile(
            "calendar_dates.txt", False,
            ("service_id", "date", "exception_type"),
            ("service_id", "date"),
        ),
        GtfsFile(
            "transfers.txt", False,
            ("transfer_type",),
            ("from_stop_id", "to_stop_id"),
            ("from_stop_id", "to_stop_id", "min_transfer_time"),
        ),
        GtfsFile(
            "pathways.txt", False,
            ("pathway_id", "from_stop_id", "to_stop_id", "pathway_mode", "is_bidirectional"),
            ("pathway_id",),
            ("length", "traversal_time", "stair_count", "max_slope", "min_width",
             "signposted_as", "reversed_signposted_as"),
        ),
        GtfsFile(
            "shapes.txt", False,
            ("shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"),
            ("shape_id", "shape_pt_sequence"),
            ("shape_dist_traveled",),
        ),
    ]
}

# Files loaded into DuckDB and checked by a Soda contract.
CHECKED_TABLES = list(FILES)

# Route types of the GTFS reference (basic values) used by IDFM.
ROUTE_TYPES = {
    "0": "Tram", "1": "Metro", "2": "Rail", "3": "Bus",
    "4": "Ferry", "5": "Cable tram", "6": "Aerial lift", "7": "Funicular",
    "11": "Trolleybus", "12": "Monorail",
}
