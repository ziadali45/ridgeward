"""Weather readings: threshold crossings raise alerts in step.

Split from telemetry, which keeps the stations. A reading that
crosses a threshold in ``vocab`` raises an alert in the same
transaction, so the alert log can never disagree with the
readings that caused it; alert lifecycle lives in weather_alerts.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.telemetry import get_station

_READING_FIELDS: tuple[str, ...] = records.field_tuple(
    "id station_code recorded_at temperature_c wind_kph gust_kph humidity_pct "
    "pressure_hpa snow_depth_cm new_snow_cm battery_pct"
)
_READING_SELECT = (
    "SELECT r.*, s.code AS station_code FROM weather_readings r "
    "JOIN weather_stations s ON s.id = r.station_id "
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
    conn: records.Connection, *, station_code: str | None = None, limit: int = 200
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


def latest_readings(conn: records.Connection) -> list[dict[str, object]]:
    """The newest reading per station, for the morning board."""
    return records.list_rows(
        conn,
        _READING_SELECT + "WHERE r.id = (SELECT r2.id FROM weather_readings r2 "
        "WHERE r2.station_id = r.station_id ORDER BY r2.recorded_at DESC, r2.id DESC LIMIT 1) "
        "ORDER BY s.code",
        (),
        _READING_FIELDS,
    )
