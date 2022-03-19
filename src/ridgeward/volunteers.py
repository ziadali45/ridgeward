"""Volunteer patrol program: onboarding gates and hours.

A volunteer becomes active only with orientation and a signed waiver on
record; hours can only be logged for active volunteers, in bounded
daily amounts. Recognition tiers derive from total hours, never from a
hand-set flag.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, vocab, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_date, now_stamp, parse_date, today_utc
from ridgeward.validation import (
    optional_choice,
    optional_text,
    require_choice,
    require_code,
    require_email,
    require_int,
    require_text,
)

_VOLUNTEER_FIELDS = (
    "id",
    "code",
    "name",
    "email",
    "phone",
    "status",
    "joined_on",
    "orientation_on",
    "waiver_on",
    "emergency_contact",
    "notes",
)
_HOURS_SELECT = (
    "SELECT h.*, v.code AS volunteer_code, z.code AS zone_code FROM volunteer_hours h "
    "JOIN volunteers v ON v.id = h.volunteer_id "
    "LEFT JOIN zones z ON z.id = h.zone_id "
)
_HOURS_FIELDS = (
    "id",
    "volunteer_code",
    "zone_code",
    "worked_on",
    "minutes",
    "activity",
    "notes",
)
MAX_DAILY_MINUTES = 16 * 60


def get_volunteer(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, "SELECT * FROM volunteers WHERE code = ?", code, "volunteer", "volunteer_not_found"
    )
    return records.row_dict(row, _VOLUNTEER_FIELDS)


def _clean_date(value: str | None, field: str) -> str | None:
    if not value:
        return None
    parsed = parse_date(value, field)
    if parsed > today_utc():
        raise ValidationError(f"{field} must not be in the future", code="date_in_future")
    return format_date(parsed)


def create_volunteer(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    email: str = "",
    phone: str = "",
    joined_on: str | None = None,
    orientation_on: str | None = None,
    waiver_on: str | None = None,
    emergency_contact: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "volunteer code")
    clean_name = require_text(name, "name", max_length=120)
    clean_email = require_email(email, "email")
    clean_phone = optional_text(phone, "phone", max_length=40)
    clean_joined = _clean_date(joined_on, "joined_on")
    clean_orientation = _clean_date(orientation_on, "orientation_on")
    clean_waiver = _clean_date(waiver_on, "waiver_on")
    clean_contact = optional_text(emergency_contact, "emergency_contact", max_length=160)
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        records.ensure_code_available(
            store.conn,
            "volunteers",
            clean_code,
            label="volunteer",
            error_code="duplicate_volunteer_code",
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO volunteers(code, name, email, phone, status, joined_on, "
            "orientation_on, waiver_on, emergency_contact, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'applicant', ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_email,
                clean_phone,
                clean_joined,
                clean_orientation,
                clean_waiver,
                clean_contact,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(actor, "create", "volunteer", new_id, {"code": clean_code})
    return get_volunteer(store.conn, clean_code)


def update_onboarding(
    store: Store,
    actor: str,
    code: str,
    *,
    orientation_on: str | None = None,
    waiver_on: str | None = None,
    emergency_contact: str | None = None,
) -> dict[str, object]:
    clean_orientation = _clean_date(orientation_on, "orientation_on")
    clean_waiver = _clean_date(waiver_on, "waiver_on")
    clean_contact = (
        optional_text(emergency_contact, "emergency_contact", max_length=160)
        if emergency_contact is not None
        else None
    )
    if clean_orientation is None and clean_waiver is None and clean_contact is None:
        raise ValidationError("nothing to update", code="no_changes")
    with store.write_transaction():
        volunteer = get_volunteer(store.conn, code)
        store.conn.execute(
            "UPDATE volunteers SET orientation_on = COALESCE(?, orientation_on), "
            "waiver_on = COALESCE(?, waiver_on), "
            "emergency_contact = COALESCE(?, emergency_contact), updated_at = ? WHERE id = ?",
            (clean_orientation, clean_waiver, clean_contact, now_stamp(), volunteer["id"]),
        )
        store.audit(
            actor,
            "volunteer_onboarding",
            "volunteer",
            records.record_id(volunteer),
            {"code": volunteer["code"]},
        )
    return get_volunteer(store.conn, code)


def set_volunteer_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.VOLUNTEER_STATUSES)
    with store.write_transaction():
        volunteer = get_volunteer(store.conn, code)
        if volunteer["status"] == clean_status:
            raise ValidationError(
                f"volunteer {volunteer['code']} is already {clean_status}", code="no_changes"
            )
        if clean_status == "active":
            missing = [
                field
                for field in ("orientation_on", "waiver_on", "emergency_contact")
                if not volunteer[field]
            ]
            if missing:
                raise ConflictError(
                    f"volunteer {volunteer['code']} cannot go active; missing {', '.join(missing)}",
                    code="volunteer_onboarding_incomplete",
                )
        store.conn.execute(
            "UPDATE volunteers SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, now_stamp(), volunteer["id"]),
        )
        store.audit(
            actor,
            "status",
            "volunteer",
            records.record_id(volunteer),
            {"code": volunteer["code"], "from": volunteer["status"], "to": clean_status},
        )
    return get_volunteer(store.conn, code)


def list_volunteers(
    conn: sqlite3.Connection, *, status: str | None = None
) -> list[dict[str, object]]:
    clean_status = optional_choice(status, "status", vocab.VOLUNTEER_STATUSES)
    return records.list_rows(
        conn,
        "SELECT * FROM volunteers WHERE (? IS NULL OR status = ?) ORDER BY code",
        (clean_status, clean_status),
        _VOLUNTEER_FIELDS,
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
    worked = parse_date(worked_on, "worked_on")
    if worked > today_utc():
        raise ValidationError("worked_on must not be in the future", code="date_in_future")
    clean_minutes = require_int(minutes, "minutes", minimum=15, maximum=MAX_DAILY_MINUTES)
    clean_activity = require_choice(activity, "activity", vocab.VOLUNTEER_ACTIVITIES)
    clean_notes = optional_text(notes, "notes")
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
            (volunteer["id"], format_date(worked)),
        ).fetchone()["total"]
        if int(day_total) + clean_minutes > MAX_DAILY_MINUTES:
            raise ValidationError(
                f"volunteer {volunteer['code']} would exceed {MAX_DAILY_MINUTES} minutes "
                f"on {format_date(worked)}",
                code="volunteer_day_too_long",
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO volunteer_hours(volunteer_id, zone_id, worked_on, minutes, "
            "activity, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                volunteer["id"],
                zone_pk,
                format_date(worked),
                clean_minutes,
                clean_activity,
                clean_notes,
                now_stamp(),
            ),
        )
        store.audit(
            actor,
            "volunteer_hours",
            "volunteer",
            records.record_id(volunteer),
            {"code": volunteer["code"], "minutes": clean_minutes, "activity": clean_activity},
        )
    row = store.conn.execute(_HOURS_SELECT + "WHERE h.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _HOURS_FIELDS)


def list_hours(
    conn: sqlite3.Connection,
    *,
    volunteer_code: str | None = None,
    activity: str | None = None,
) -> list[dict[str, object]]:
    volunteer_pk = (
        records.record_id(get_volunteer(conn, volunteer_code)) if volunteer_code else None
    )
    clean_activity = optional_choice(activity, "activity", vocab.VOLUNTEER_ACTIVITIES)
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


def volunteer_summary(conn: sqlite3.Connection) -> dict[str, object]:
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
