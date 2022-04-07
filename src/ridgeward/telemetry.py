"""Weather stations and their readings.

A reading that crosses a threshold in ``vocab`` raises an alert in the
same transaction, so the alert log can never disagree with the
readings that caused it; alert lifecycle lives in weather_alerts.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_STATION_SELECT = (
    "SELECT s.*, z.code AS zone_code FROM weather_stations s LEFT JOIN zones z ON z.id = s.zone_id "
)
_STATION_FIELDS = (
    "id",
    "code",
    "zone_code",
    "name",
    "elevation_m",
    "status",
    "installed_on",
    "notes",
)
_READING_FIELDS = (
    "id",
    "station_code",
    "recorded_at",
    "temperature_c",
    "wind_kph",
    "gust_kph",
    "humidity_pct",
    "pressure_hpa",
    "snow_depth_cm",
    "new_snow_cm",
    "battery_pct",
)
_READING_SELECT = (
    "SELECT r.*, s.code AS station_code FROM weather_readings r "
    "JOIN weather_stations s ON s.id = r.station_id "
)


get_station = records.code_getter(
    _STATION_SELECT + "WHERE s.code = ?", _STATION_FIELDS, "weather station", "station_not_found"
)


def create_station(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    zone_code: str | None = None,
    elevation_m: int | None = None,
    status: str = "active",
    installed_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "station code")
    clean_name = validation.require_text(name, "name", max_length=120)
    clean_status = validation.require_choice(status, "status", vocab.STATION_STATUSES)
    clean_elevation = validation.optional_int(elevation_m, "elevation_m", minimum=0, maximum=9000)
    clean_installed = (
        timeutil.format_date(timeutil.parse_date(installed_on, "installed_on"))
        if installed_on
        else None
    )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        records.ensure_code_available(
            store.conn,
            "weather_stations",
            clean_code,
            label="weather station",
            error_code="duplicate_station_code",
        )
        store.insert_audited(
            actor,
            "create",
            "weather_station",
            "INSERT INTO weather_stations(code, zone_id, name, elevation_m, status, "
            "installed_on, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone_pk,
                clean_name,
                clean_elevation,
                clean_status,
                clean_installed,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code},
        )
    return get_station(store.conn, clean_code)


def set_station_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.STATION_STATUSES)
    with store.write_transaction():
        station = get_station(store.conn, code)
        if station["status"] == clean_status:
            raise ValidationError(
                f"station {station['code']} is already {clean_status}", code="no_changes"
            )
        store.conn.execute(
            "UPDATE weather_stations SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), station["id"]),
        )
        store.audit(
            actor,
            "status",
            "weather_station",
            records.record_id(station),
            {"code": station["code"], "from": station["status"], "to": clean_status},
        )
    return get_station(store.conn, code)


def list_stations(
    conn: sqlite3.Connection, *, status: str | None = None, zone_code: str | None = None
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.STATION_STATUSES)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    return records.list_rows(
        conn,
        _STATION_SELECT
        + "WHERE (? IS NULL OR s.status = ?) AND (? IS NULL OR s.zone_id = ?) ORDER BY s.code",
        (clean_status, clean_status, zone_pk, zone_pk),
        _STATION_FIELDS,
    )


def _alerts_for(reading: dict[str, int | None]) -> list[tuple[str, str, str]]:
    """Threshold crossings in one reading: (kind, severity, detail)."""
    found: list[tuple[str, str, str]] = []
    wind = reading["wind_kph"]
    gust = reading["gust_kph"]
    peak = max(value for value in (wind, gust) if value is not None) if (wind or gust) else None
    if peak is not None and peak >= vocab.WIND_ALERT_KPH:
        severity = "critical" if peak >= vocab.WIND_CRITICAL_KPH else "warning"
        found.append(("high_wind", severity, f"wind peaked at {peak} kph"))
    temperature = reading["temperature_c"]
    if temperature is not None and temperature <= vocab.COLD_ALERT_C:
        severity = "critical" if temperature <= vocab.COLD_CRITICAL_C else "warning"
        found.append(("extreme_cold", severity, f"temperature {temperature} C"))
    battery = reading["battery_pct"]
    if battery is not None and battery <= vocab.LOW_BATTERY_PCT:
        found.append(("low_battery", "watch", f"battery at {battery}%"))
    snowfall = reading["new_snow_cm"]
    if snowfall is not None and snowfall >= vocab.HEAVY_SNOWFALL_CM:
        found.append(("heavy_snowfall", "warning", f"{snowfall} cm of new snow"))
    return found


def add_reading(
    store: Store,
    actor: str,
    *,
    station_code: str,
    recorded_at: str | None = None,
    temperature_c: int | None = None,
    wind_kph: int | None = None,
    gust_kph: int | None = None,
    humidity_pct: int | None = None,
    pressure_hpa: int | None = None,
    snow_depth_cm: int | None = None,
    new_snow_cm: int | None = None,
    battery_pct: int | None = None,
) -> dict[str, object]:
    recorded = (
        timeutil.parse_datetime(recorded_at, "recorded_at") if recorded_at else timeutil.now_utc()
    )
    if recorded > timeutil.now_utc():
        raise ValidationError("recorded_at must not be in the future", code="date_in_future")
    values: dict[str, int | None] = {
        "temperature_c": validation.optional_int(
            temperature_c, "temperature_c", minimum=-60, maximum=45
        ),
        "wind_kph": validation.optional_int(wind_kph, "wind_kph", minimum=0, maximum=300),
        "gust_kph": validation.optional_int(gust_kph, "gust_kph", minimum=0, maximum=350),
        "humidity_pct": validation.optional_int(
            humidity_pct, "humidity_pct", minimum=0, maximum=100
        ),
        "pressure_hpa": validation.optional_int(
            pressure_hpa, "pressure_hpa", minimum=500, maximum=1100
        ),
        "snow_depth_cm": validation.optional_int(
            snow_depth_cm, "snow_depth_cm", minimum=0, maximum=1000
        ),
        "new_snow_cm": validation.optional_int(new_snow_cm, "new_snow_cm", minimum=0, maximum=300),
        "battery_pct": validation.optional_int(battery_pct, "battery_pct", minimum=0, maximum=100),
    }
    if all(value is None for value in values.values()):
        raise ValidationError("a reading needs at least one measured value", code="reading_empty")
    wind, gust = values["wind_kph"], values["gust_kph"]
    if wind is not None and gust is not None and gust < wind:
        raise ValidationError("gust_kph must not be below wind_kph", code="gust_below_wind")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        station = get_station(store.conn, station_code)
        if station["status"] == "retired":
            raise ConflictError(
                f"station {station['code']} is retired and takes no readings",
                code="station_retired",
            )
        existing = store.conn.execute(
            "SELECT id FROM weather_readings WHERE station_id = ? AND recorded_at = ?",
            (station["id"], timeutil.format_datetime(recorded)),
        ).fetchone()
        if existing is not None:
            stamp = timeutil.format_datetime(recorded)
            raise ConflictError(
                f"station {station['code']} already has a reading at {stamp}",
                code="duplicate_reading",
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO weather_readings(station_id, recorded_at, temperature_c, wind_kph, "
            "gust_kph, humidity_pct, pressure_hpa, snow_depth_cm, new_snow_cm, battery_pct, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                station["id"],
                timeutil.format_datetime(recorded),
                values["temperature_c"],
                wind,
                gust,
                values["humidity_pct"],
                values["pressure_hpa"],
                values["snow_depth_cm"],
                values["new_snow_cm"],
                values["battery_pct"],
                stamp,
            ),
        )
        raised = []
        for kind, severity, detail in _alerts_for(values):
            alert_id = records.insert(
                store.conn,
                "INSERT INTO weather_alerts(station_id, reading_id, kind, severity, status, "
                "detail, created_at, updated_at) VALUES (?, ?, ?, ?, 'open', ?, ?, ?)",
                (station["id"], new_id, kind, severity, detail, stamp, stamp),
            )
            raised.append({"id": alert_id, "kind": kind, "severity": severity, "detail": detail})
        store.audit(
            actor,
            "reading",
            "weather_station",
            records.record_id(station),
            {"code": station["code"], "alerts": [alert["kind"] for alert in raised]},
        )
    row = store.conn.execute(_READING_SELECT + "WHERE r.id = ?", (new_id,)).fetchone()
    result = records.row_dict(row, _READING_FIELDS)
    result["alerts_raised"] = raised
    return result


def list_readings(
    conn: sqlite3.Connection, *, station_code: str | None = None, limit: int = 200
) -> list[dict[str, object]]:
    station_pk = records.record_id(get_station(conn, station_code)) if station_code else None
    clean_limit = validation.require_int(limit, "limit", minimum=1, maximum=5000)
    return records.list_rows(
        conn,
        _READING_SELECT
        + "WHERE (? IS NULL OR r.station_id = ?) ORDER BY r.recorded_at DESC, r.id DESC LIMIT ?",
        (station_pk, station_pk, clean_limit),
        _READING_FIELDS,
    )


def latest_readings(conn: sqlite3.Connection) -> list[dict[str, object]]:
    """The newest reading per station, for the morning board."""
    return records.list_rows(
        conn,
        _READING_SELECT + "WHERE r.id = (SELECT r2.id FROM weather_readings r2 "
        "WHERE r2.station_id = r.station_id ORDER BY r2.recorded_at DESC, r2.id DESC LIMIT 1) "
        "ORDER BY s.code",
        (),
        _READING_FIELDS,
    )
