"""Weather stations.

Readings live in ``telemetry_readings``; a station is a coded
register row in a zone, and readings refuse a retired station.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.declared_creates import creator
from ridgeward.register_lists import listing

_STATION_SELECT = (
    "SELECT s.*, z.code AS zone_code FROM weather_stations s LEFT JOIN zones z ON z.id = s.zone_id "
)
_STATION_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code zone_code name elevation_m status installed_on notes"
)


get_station = records.code_getter(
    _STATION_SELECT + "WHERE s.code = ?", _STATION_FIELDS, "weather station", "station_not_found"
)


create_station = creator(
    "weather_stations",
    "weather_station",
    "weather station",
    "duplicate_station_code",
    get_station,
    (
        ("code", validation.code_field("station code")),
        ("name", validation.text("name", 120)),
        ("status", validation.choice("status", vocab.STATION_STATUSES), "active"),
        ("elevation_m", validation.optional_int_field("elevation_m", 9000), None),
        (
            "installed_on",
            lambda v: timeutil.format_date(timeutil.parse_date(v, "installed_on")) if v else None,
            None,
        ),
        ("notes", validation.optional("notes"), ""),
        ("zone_code", None, None),
    ),
    "code zone_id name elevation_m status installed_on notes",
    prepare=zones.zone_prepare,
)


set_station_status = records.status_setter(
    get_station, vocab.STATION_STATUSES, "weather_stations", "weather_station", "station"
)


list_stations = listing(
    _STATION_SELECT,
    _STATION_FIELDS,
    (
        ("status", "s.status", vocab.STATION_STATUSES),
        ("zone_code", "s.zone_id", lambda conn, v: zones.zone_id(conn, str(v)) if v else None),
    ),
    search_columns=(),
)
