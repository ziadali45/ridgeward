"""Weather and avalanche observations, and trail closures.

A closure drives the zone status: opening an active closure closes the
zone, and lifting the last active closure reopens it. Overlapping active
closures on one zone are refused so the reason on record stays unambiguous.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.store import Store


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


def _closure_dict(row: records.Row) -> dict[str, object]:
    return records.row_dict(
        row, ("id", "zone_code", "starts_at", "ends_at", "reason", "status", "note")
    )


_CLOSURE_SELECT = (
    "SELECT c.*, z.code AS zone_code FROM closures c JOIN zones z ON z.id = c.zone_id "
)


def create_closure(
    store: Store,
    actor: str,
    *,
    zone_code: str,
    reason: str,
    starts_at: str | None = None,
    ends_at: str | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_reason = validation.require_choice(reason, "reason", vocab.CLOSURE_REASONS)
    starts = timeutil.parse_datetime(starts_at, "starts_at") if starts_at else timeutil.now_utc()
    ends = timeutil.parse_datetime(ends_at, "ends_at") if ends_at else None
    if ends is not None and ends <= starts:
        raise ValidationError("ends_at must be after starts_at", code="closure_window_invalid")
    clean_note = validation.optional_text(note, "note", max_length=1000)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        overlap = store.conn.execute(
            "SELECT id FROM closures WHERE zone_id = ? AND status = 'active' "
            "AND starts_at < COALESCE(?, '9999-12-31T23:59:59') "
            "AND COALESCE(ends_at, '9999-12-31T23:59:59') > ?",
            (
                zone["id"],
                timeutil.format_datetime(ends) if ends else None,
                timeutil.format_datetime(starts),
            ),
        ).fetchone()
        if overlap is not None:
            raise ConflictError(
                f"zone {zone['code']} already has an active closure in that window",
                code="closure_overlap",
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO closures(zone_id, starts_at, ends_at, reason, status, note, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                zone["id"],
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends) if ends else None,
                clean_reason,
                clean_note,
                stamp,
                stamp,
            ),
        )
        store.execute_audited(
            actor,
            "create",
            "closure",
            new_id,
            "UPDATE zones SET status = 'closed', updated_at = ? WHERE id = ?",
            (stamp, zone["id"]),
            {"zone": zone["code"], "reason": clean_reason},
        )
    row = store.conn.execute(_CLOSURE_SELECT + "WHERE c.id = ?", (new_id,)).fetchone()
    return _closure_dict(row)


def lift_closure(store: Store, actor: str, closure_id: int) -> dict[str, object]:
    clean_id = validation.require_int(closure_id, "closure_id", minimum=1)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        row = store.conn.execute(_CLOSURE_SELECT + "WHERE c.id = ?", (clean_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"no closure with id {clean_id}", code="closure_not_found")
        if row["status"] == "lifted":
            raise ValidationError(f"closure {clean_id} is already lifted", code="no_changes")
        store.conn.execute(
            "UPDATE closures SET status = 'lifted', updated_at = ? WHERE id = ?", (stamp, clean_id)
        )
        remaining = store.conn.execute(
            "SELECT COUNT(*) AS n FROM closures WHERE zone_id = ? AND status = 'active'",
            (row["zone_id"],),
        ).fetchone()
        if int(remaining["n"]) == 0:
            store.conn.execute(
                "UPDATE zones SET status = 'open', updated_at = ? "
                "WHERE id = ? AND status = 'closed'",
                (stamp, row["zone_id"]),
            )
        store.audit(actor, "lift", "closure", clean_id, {"zone": row["zone_code"]})
    lifted = store.conn.execute(_CLOSURE_SELECT + "WHERE c.id = ?", (clean_id,)).fetchone()
    return _closure_dict(lifted)


def list_closures(
    conn: records.Connection,
    *,
    zone_code: str | None = None,
    status: str | None = None,
    limit: int = 200,
) -> list[dict[str, object]]:
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_status = validation.optional_choice(status, "status", vocab.CLOSURE_STATUSES)
    rows = conn.execute(
        _CLOSURE_SELECT + "WHERE (? IS NULL OR c.zone_id = ?) AND (? IS NULL OR c.status = ?) "
        "ORDER BY c.starts_at DESC, c.id DESC LIMIT ?",
        (zone_pk, zone_pk, clean_status, clean_status, limit),
    ).fetchall()
    return [_closure_dict(row) for row in rows]


def observation_trends(
    conn: records.Connection,
    *,
    as_of: str | None = None,
    days: int = 7,
    zone_code: str | None = None,
) -> dict[str, object]:
    """Field-observation trend over a window ending at ``as_of``.

    Temperature and danger averages are hundredths (``-550`` is
    -5.50 C; ``350`` is danger 3.50) over the observations that
    actually recorded them -- a missing reading is not a zero.
    New snow sums only recorded amounts. The report answers
    negative while any avalanche observation in the window rated
    danger 4 or 5, so a quiet summary cannot bury a high day.
    """
    from datetime import timedelta

    span = validation.require_int(days, "days", minimum=1, maximum=365)
    end = timeutil.parse_datetime(as_of, "as_of") if as_of else timeutil.now_utc()
    start = end - timedelta(days=span)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    rows = conn.execute(
        "SELECT o.kind, o.observed_at, o.temperature_c, o.wind_kph, "
        "o.new_snow_cm, o.danger_level, z.code AS zone_code FROM observations o "
        "LEFT JOIN zones z ON z.id = o.zone_id "
        "WHERE o.observed_at >= ? AND o.observed_at < ? "
        "AND (? IS NULL OR o.zone_id = ?) ORDER BY o.observed_at, o.id",
        (timeutil.format_datetime(start), timeutil.format_datetime(end), zone_pk, zone_pk),
    ).fetchall()

    def average(values: list[int]) -> int | None:
        return round(100 * sum(values) / len(values)) if values else None

    by_kind: dict[str, dict[str, object]] = {}
    for kind in vocab.OBSERVATION_KINDS:
        subset = [row for row in rows if row["kind"] == kind]
        if not subset:
            continue
        by_kind[kind] = {
            "observations": len(subset),
            "latest_at": subset[-1]["observed_at"],
            "avg_temperature_c_x100": average(
                [int(r["temperature_c"]) for r in subset if r["temperature_c"] is not None]
            ),
            "max_wind_kph": max(
                (int(r["wind_kph"]) for r in subset if r["wind_kph"] is not None), default=None
            ),
            "total_new_snow_cm": sum(
                int(r["new_snow_cm"]) for r in subset if r["new_snow_cm"] is not None
            ),
            "avg_danger_x100": average(
                [int(r["danger_level"]) for r in subset if r["danger_level"] is not None]
            ),
            "max_danger_level": max(
                (int(r["danger_level"]) for r in subset if r["danger_level"] is not None),
                default=None,
            ),
        }
    high_danger = [
        {
            "observed_at": row["observed_at"],
            "zone_code": row["zone_code"],
            "danger_level": int(row["danger_level"]),
        }
        for row in rows
        if row["danger_level"] is not None and int(row["danger_level"]) >= 4
    ]
    return {
        "from_at": timeutil.format_datetime(start),
        "to_at": timeutil.format_datetime(end),
        "days": span,
        "zone_code": zone_code,
        "observations": len(rows),
        "by_kind": by_kind,
        "high_danger_count": len(high_danger),
        "high_danger": high_danger,
    }


def closure_history(
    conn: records.Connection,
    *,
    as_of: str | None = None,
    zone_code: str | None = None,
) -> dict[str, object]:
    """Zone closure history: how long terrain was shut, and why.

    Closed minutes clip each closure to ``as_of``: an active
    closure counts until its planned end or ``as_of``, whichever
    is earlier; a lifted closure counts until the earlier of its
    planned end and the lift stamp. Overlapping closures on one
    zone are refused at creation, so per-zone minutes never
    double-count. Answers negative while any closure is active
    past its planned end (overdue to lift or extend).
    """
    moment = timeutil.parse_datetime(as_of, "as_of") if as_of else timeutil.now_utc()
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    rows = conn.execute(
        "SELECT c.id, c.starts_at, c.ends_at, c.reason, c.status, c.updated_at, "
        "z.code AS zone_code FROM closures c JOIN zones z ON z.id = c.zone_id "
        "WHERE (? IS NULL OR c.zone_id = ?) ORDER BY c.starts_at, c.id",
        (zone_pk, zone_pk),
    ).fetchall()
    by_zone: dict[str, dict[str, object]] = {}
    by_reason: dict[str, dict[str, int]] = {}
    overdue: list[dict[str, object]] = []
    for row in rows:
        starts = timeutil.parse_stored_datetime(str(row["starts_at"]))
        planned_end = (
            timeutil.parse_stored_datetime(str(row["ends_at"])) if row["ends_at"] else None
        )
        if row["status"] == "lifted":
            lift_stamp = timeutil.parse_stored_datetime(str(row["updated_at"]))
            effective_end = min(planned_end, lift_stamp) if planned_end else lift_stamp
        else:
            effective_end = min(planned_end, moment) if planned_end else moment
        minutes = max(0, int((min(effective_end, moment) - starts).total_seconds() // 60))
        entry = by_zone.setdefault(
            str(row["zone_code"]),
            {
                "zone_code": row["zone_code"],
                "closures": 0,
                "active": 0,
                "lifted": 0,
                "closed_minutes": 0,
                "longest_closure_minutes": 0,
                "reasons": {},
            },
        )
        entry["closures"] = int(str(entry["closures"])) + 1
        entry[str(row["status"])] = int(str(entry[str(row["status"])])) + 1
        entry["closed_minutes"] = int(str(entry["closed_minutes"])) + minutes
        entry["longest_closure_minutes"] = max(int(str(entry["longest_closure_minutes"])), minutes)
        reasons = entry["reasons"]
        assert isinstance(reasons, dict)
        reasons[str(row["reason"])] = int(reasons.get(str(row["reason"]), 0)) + 1
        reason_entry = by_reason.setdefault(
            str(row["reason"]), {"closures": 0, "closed_minutes": 0}
        )
        reason_entry["closures"] += 1
        reason_entry["closed_minutes"] += minutes
        if row["status"] == "active" and planned_end is not None and planned_end < moment:
            overdue.append(
                {
                    "closure_id": int(row["id"]),
                    "zone_code": row["zone_code"],
                    "reason": row["reason"],
                    "ends_at": row["ends_at"],
                    "overdue_minutes": int((moment - planned_end).total_seconds() // 60),
                }
            )
    zone_rows = sorted(
        by_zone.values(),
        key=lambda item: (-int(str(item["closed_minutes"])), str(item["zone_code"])),
    )
    return {
        "as_of": timeutil.format_datetime(moment),
        "zone_code": zone_code,
        "closures": len(rows),
        "total_closed_minutes": sum(int(str(z["closed_minutes"])) for z in zone_rows),
        "by_zone": zone_rows,
        "by_reason": dict(sorted(by_reason.items())),
        "overdue_count": len(overdue),
        "overdue": overdue,
    }
