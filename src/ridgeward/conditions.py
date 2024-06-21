"""Weather and avalanche observations.

Trail closures live in ``trail_closures`` and are re-exported here
so condition commands keep one import home.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.errors import ValidationError
from ridgeward.store import Store
from ridgeward.trail_closures import create_closure, lift_closure, list_closures

__all__ = [
    "add_observation",
    "create_closure",
    "lift_closure",
    "list_closures",
    "list_observations",
]


def add_observation(
    store: Store,
    actor: str,
    *,
    kind: str,
    summary: str,
    observer: str,
    observed_at: str | None = None,
    zone_code: str | None = None,
    temperature_c: int | None = None,
    wind_kph: int | None = None,
    new_snow_cm: int | None = None,
    danger_level: int | None = None,
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab.OBSERVATION_KINDS)
    clean_summary = validation.require_text(summary, "summary", max_length=500)
    clean_observer = validation.require_text(observer, "observer", max_length=120)
    observed = (
        timeutil.parse_datetime(observed_at, "observed_at") if observed_at else timeutil.now_utc()
    )
    if observed > timeutil.now_utc():
        raise ValidationError("observed_at must not be in the future", code="date_in_future")
    clean_temp = validation.optional_int(temperature_c, "temperature_c", minimum=-60, maximum=45)
    clean_wind = validation.optional_int(wind_kph, "wind_kph", minimum=0, maximum=300)
    clean_snow = validation.optional_int(new_snow_cm, "new_snow_cm", minimum=0, maximum=300)
    clean_danger = validation.optional_int(danger_level, "danger_level", minimum=1, maximum=5)
    if clean_kind == "avalanche" and clean_danger is None:
        raise ValidationError(
            "avalanche observations require a danger_level from 1 to 5",
            code="danger_level_required",
        )
    if clean_kind == "weather" and clean_temp is None and clean_wind is None and clean_snow is None:
        raise ValidationError(
            "weather observations require at least one of temperature_c, wind_kph, new_snow_cm",
            code="weather_reading_required",
        )
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        new_id = store.insert_audited(
            actor,
            "create",
            "observation",
            "INSERT INTO observations(zone_id, observed_at, kind, temperature_c, "
            "wind_kph, new_snow_cm, danger_level, summary, observer, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                zone_pk,
                timeutil.format_datetime(observed),
                clean_kind,
                clean_temp,
                clean_wind,
                clean_snow,
                clean_danger,
                clean_summary,
                clean_observer,
                timeutil.now_stamp(),
            ),
            {"kind": clean_kind},
        )
    row = store.conn.execute(
        "SELECT o.*, z.code AS zone_code FROM observations o "
        "LEFT JOIN zones z ON z.id = o.zone_id WHERE o.id = ?",
        (new_id,),
    ).fetchone()
    return _observation_dict(row)


def _observation_dict(row: records.Row) -> dict[str, object]:
    return records.row_dict(
        row,
        (
            "id",
            "zone_code",
            "observed_at",
            "kind",
            "temperature_c",
            "wind_kph",
            "new_snow_cm",
            "danger_level",
            "summary",
            "observer",
        ),
    )


def list_observations(
    conn: records.Connection,
    *,
    kind: str | None = None,
    zone_code: str | None = None,
    limit: int = 200,
) -> list[dict[str, object]]:
    clean_kind = validation.optional_choice(kind, "kind", vocab.OBSERVATION_KINDS)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_limit = validation.require_int(limit, "limit", minimum=1, maximum=5000)
    rows = conn.execute(
        "SELECT o.*, z.code AS zone_code FROM observations o "
        "LEFT JOIN zones z ON z.id = o.zone_id "
        "WHERE (? IS NULL OR o.kind = ?) AND (? IS NULL OR o.zone_id = ?) "
        "ORDER BY o.observed_at DESC, o.id DESC LIMIT ?",
        (clean_kind, clean_kind, zone_pk, zone_pk, clean_limit),
    ).fetchall()
    return [_observation_dict(row) for row in rows]
