"""Conditions reports: observation trends and closure history.

conditions records observations and drives zone status from
closures; this module reads that record back -- how danger,
temperature, and wind moved over a window, and which zones
were closed for how long -- so the write path and the
reporting arithmetic stay separate."""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab, zones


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
        reasons = records.dict_value(entry["reasons"], "reasons")
        reasons[str(row["reason"])] = int(str(reasons.get(str(row["reason"]), 0))) + 1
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
