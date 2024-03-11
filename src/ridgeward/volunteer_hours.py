"""Volunteer hours, recognition tiers, and summary.

Split from ``volunteers``: hour logging and the recognition
summary; enrolment and onboarding stay there."""

from __future__ import annotations

from ridgeward import (
    records,
    timeutil,
    validation,
    vocab,
    zones,
)
from ridgeward.errors import (
    ConflictError,
    ValidationError,
)
from ridgeward.store import Store
from ridgeward.volunteers import (
    _HOURS_FIELDS,
    _HOURS_SELECT,
    MAX_DAILY_MINUTES,
    get_volunteer,
)


def log_hours(
    store: Store,
    actor: str,
    *,
    volunteer_code: str,
    worked_on: str,
    minutes: int,
    activity: str,
    zone_code: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    worked = timeutil.parse_date(worked_on, "worked_on")
    if worked > timeutil.today_utc():
        raise ValidationError("worked_on must not be in the future", code="date_in_future")
    clean_minutes = validation.require_int(
        minutes, "minutes", minimum=15, maximum=MAX_DAILY_MINUTES
    )
    clean_activity = validation.require_choice(activity, "activity", vocab.VOLUNTEER_ACTIVITIES)
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        volunteer = get_volunteer(store.conn, volunteer_code)
        if volunteer["status"] != "active":
            raise ConflictError(
                f"volunteer {volunteer['code']} is {volunteer['status']}; "
                "only active volunteers log hours",
                code="volunteer_not_active",
            )
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        day_total = store.conn.execute(
            "SELECT COALESCE(SUM(minutes), 0) AS total FROM volunteer_hours "
            "WHERE volunteer_id = ? AND worked_on = ?",
            (volunteer["id"], timeutil.format_date(worked)),
        ).fetchone()["total"]
        if int(day_total) + clean_minutes > MAX_DAILY_MINUTES:
            raise ValidationError(
                f"volunteer {volunteer['code']} would exceed {MAX_DAILY_MINUTES} minutes "
                f"on {timeutil.format_date(worked)}",
                code="volunteer_day_too_long",
            )
        new_id = store.insert_audited(
            actor,
            "volunteer_hours",
            "volunteer",
            "INSERT INTO volunteer_hours(volunteer_id, zone_id, worked_on, minutes, "
            "activity, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                volunteer["id"],
                zone_pk,
                timeutil.format_date(worked),
                clean_minutes,
                clean_activity,
                clean_notes,
                timeutil.now_stamp(),
            ),
            {"code": volunteer["code"], "minutes": clean_minutes, "activity": clean_activity},
            entity_id=records.record_id(volunteer),
        )
    row = store.conn.execute(_HOURS_SELECT + "WHERE h.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _HOURS_FIELDS)


def list_hours(
    conn: records.Connection,
    *,
    volunteer_code: str | None = None,
    activity: str | None = None,
) -> list[dict[str, object]]:
    volunteer_pk = (
        records.record_id(get_volunteer(conn, volunteer_code)) if volunteer_code else None
    )
    clean_activity = validation.optional_choice(activity, "activity", vocab.VOLUNTEER_ACTIVITIES)
    return records.list_rows(
        conn,
        _HOURS_SELECT + "WHERE (? IS NULL OR h.volunteer_id = ?) AND (? IS NULL OR h.activity = ?) "
        "ORDER BY h.worked_on DESC, h.id DESC",
        (volunteer_pk, volunteer_pk, clean_activity, clean_activity),
        _HOURS_FIELDS,
    )


def recognition_tier(total_minutes: int) -> str | None:
    hours = total_minutes // 60
    for threshold, tier in vocab.RECOGNITION_TIERS:
        if hours >= threshold:
            return tier
    return None


def volunteer_summary(conn: records.Connection) -> dict[str, object]:
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM volunteers GROUP BY status"
    ).fetchall()
    leaders = conn.execute(
        "SELECT v.code, v.name, COALESCE(SUM(h.minutes), 0) AS minutes "
        "FROM volunteers v LEFT JOIN volunteer_hours h ON h.volunteer_id = v.id "
        "GROUP BY v.id ORDER BY minutes DESC, v.code LIMIT 20"
    ).fetchall()
    by_activity = conn.execute(
        "SELECT activity, SUM(minutes) AS minutes FROM volunteer_hours "
        "GROUP BY activity ORDER BY minutes DESC"
    ).fetchall()
    return {
        "volunteers_by_status": {row["status"]: row["n"] for row in by_status},
        "minutes_by_activity": {row["activity"]: row["minutes"] for row in by_activity},
        "leaders": [
            {
                "code": row["code"],
                "name": row["name"],
                "minutes": row["minutes"],
                "hours": round(int(row["minutes"]) / 60, 2),
                "recognition_tier": recognition_tier(int(row["minutes"])),
            }
            for row in leaders
        ],
    }
