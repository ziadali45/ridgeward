"""Shifts and assignments, with conflict and certification rules.

Assignment is the safety-critical write: the member must be active, hold
every certification the role requires on the shift date, and not already
be rostered on an overlapping shift. All checks re-read inside the write
transaction so two dispatchers cannot double-book the same patroller.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import members, records, roster, standdowns, timeutil, validation, vocab, zones
from ridgeward.errors import (
    CertificationError,
    ConflictError,
    NotFoundError,
    ScheduleConflictError,
    ValidationError,
)
from ridgeward.store import Store

MAX_SHIFT_HOURS = 16
ACTIVE_ASSIGNMENT_STATUSES = ("assigned", "confirmed")


def _shift_dict(row: sqlite3.Row) -> dict[str, object]:
    return records.row_dict(
        row,
        (
            "id",
            "code",
            "zone_code",
            "starts_at",
            "ends_at",
            "min_staff",
            "status",
            "notes",
            "assigned_count",
        ),
    )


_SHIFT_SELECT = (
    "SELECT s.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM assignments a WHERE a.shift_id = s.id "
    " AND a.status IN ('assigned', 'confirmed')) AS assigned_count "
    "FROM shifts s JOIN zones z ON z.id = s.zone_id "
)


def get_shift(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SHIFT_SELECT + "WHERE s.code = ?", code, label="shift", error_code="shift_not_found"
    )
    return _shift_dict(row)


def create_shift(
    store: Store,
    actor: str,
    *,
    code: str,
    zone_code: str,
    starts_at: str,
    ends_at: str,
    min_staff: int = 2,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "shift code")
    starts = timeutil.parse_datetime(starts_at, "starts_at")
    ends = timeutil.parse_datetime(ends_at, "ends_at")
    if ends <= starts:
        raise ValidationError("ends_at must be after starts_at", code="shift_window_invalid")
    if ends - starts > timedelta(hours=MAX_SHIFT_HOURS):
        raise ValidationError(
            f"a shift may not exceed {MAX_SHIFT_HOURS} hours", code="shift_too_long"
        )
    clean_min = validation.require_int(min_staff, "min_staff", minimum=1, maximum=50)
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code)
        records.ensure_code_available(
            store.conn, "shifts", clean_code, label="shift", error_code="duplicate_shift_code"
        )
        store.insert_audited(
            actor,
            "create",
            "shift",
            "INSERT INTO shifts(code, zone_id, starts_at, ends_at, min_staff, status, "
            "notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'planned', ?, ?, ?)",
            (
                clean_code,
                zone_pk,
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends),
                clean_min,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code},
        )
    return get_shift(store.conn, clean_code)


def set_shift_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.SHIFT_STATUSES)
    with store.write_transaction():
        shift = get_shift(store.conn, code)
        if shift["status"] == "cancelled" and clean_status != "cancelled":
            raise ConflictError(
                f"shift {shift['code']} is cancelled and cannot be reopened", code="shift_cancelled"
            )
        if shift["status"] == clean_status:
            raise ValidationError(
                f"shift {shift['code']} is already {clean_status}", code="no_changes"
            )
        store.conn.execute(
            "UPDATE shifts SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), shift["id"]),
        )
        store.audit(
            actor,
            "status",
            "shift",
            records.record_id(shift),
            {"code": shift["code"], "from": shift["status"], "to": clean_status},
        )
    return get_shift(store.conn, code)


def list_shifts(
    conn: sqlite3.Connection,
    *,
    zone_code: str | None = None,
    status: str | None = None,
    from_at: str | None = None,
    to_at: str | None = None,
    limit: int = 500,
) -> list[dict[str, object]]:
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_status = validation.optional_choice(status, "status", vocab.SHIFT_STATUSES)
    window_start = (
        timeutil.format_datetime(timeutil.parse_datetime(from_at, "from")) if from_at else None
    )
    window_end = timeutil.format_datetime(timeutil.parse_datetime(to_at, "to")) if to_at else None
    if window_start and window_end and window_end <= window_start:
        raise ValidationError("--to must be after --from", code="shift_window_invalid")
    rows = conn.execute(
        _SHIFT_SELECT + "WHERE (? IS NULL OR s.zone_id = ?) AND (? IS NULL OR s.status = ?) "
        "AND (? IS NULL OR s.ends_at > ?) AND (? IS NULL OR s.starts_at < ?) "
        "ORDER BY s.starts_at, s.code LIMIT ?",
        (
            zone_pk,
            zone_pk,
            clean_status,
            clean_status,
            window_start,
            window_start,
            window_end,
            window_end,
            limit,
        ),
    ).fetchall()
    return [_shift_dict(row) for row in rows]


def assign_member(
    store: Store, actor: str, *, shift_code: str, member_code: str, assignment_role: str
) -> dict[str, object]:
    clean_role = validation.require_choice(
        assignment_role, "assignment_role", vocab.ASSIGNMENT_ROLES
    )
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        shift = get_shift(store.conn, shift_code)
        if shift["status"] in ("cancelled", "completed"):
            raise ConflictError(
                f"shift {shift['code']} is {shift['status']} and takes no assignments",
                code="shift_not_assignable",
            )
        member = members.get_member(store.conn, member_code)
        if member["status"] != "active":
            raise ConflictError(
                f"member {member['code']} is {member['status']}, not active",
                code="member_not_active",
            )
        shift_date = timeutil.parse_stored_datetime(str(shift["starts_at"])).date()
        held = members.valid_certification_kinds(store.conn, records.record_id(member), shift_date)
        missing = [
            kind for kind in vocab.ROLE_REQUIRED_CERTIFICATIONS[clean_role] if kind not in held
        ]
        if missing:
            raise CertificationError(
                f"member {member['code']} lacks valid {', '.join(missing)} "
                f"certification on {shift_date.isoformat()} for role {clean_role}"
            )
        block = roster.blocking_block(
            store.conn, records.record_id(member), str(shift["starts_at"]), str(shift["ends_at"])
        )
        if block is not None:
            raise ScheduleConflictError(
                f"member {member['code']} has a {block['kind']} block "
                f"({block['starts_at']} to {block['ends_at']}) covering shift {shift['code']}",
                code="member_unavailable",
            )
        standdown = standdowns.active_standdown_on(
            store.conn, records.record_id(member), shift_date
        )
        if standdown is not None:
            raise ScheduleConflictError(
                f"member {member['code']} is stood down by {standdown['code']} "
                f"({standdown['starts_on']} to {standdown['ends_on']}, "
                f"{standdown['reason']}) covering shift {shift['code']}",
                code="member_stood_down",
            )
        declared = roster.declared_unavailable(
            store.conn, records.record_id(member), str(shift["starts_at"]), str(shift["ends_at"])
        )
        if declared is not None:
            raise ScheduleConflictError(
                f"member {member['code']} declared unavailable on {declared['on_date']} "
                f"covering shift {shift['code']}",
                code="member_unavailable",
            )
        clash = store.conn.execute(
            "SELECT s.code AS code FROM assignments a JOIN shifts s ON s.id = a.shift_id "
            "WHERE a.member_id = ? AND a.status IN ('assigned', 'confirmed') "
            "AND s.status NOT IN ('cancelled') AND s.starts_at < ? AND s.ends_at > ?",
            (member["id"], shift["ends_at"], shift["starts_at"]),
        ).fetchone()
        if clash is not None:
            raise ScheduleConflictError(
                f"member {member['code']} is already assigned to overlapping shift {clash['code']}"
            )
        new_id = store.insert_audited(
            actor,
            "assign",
            "assignment",
            "INSERT INTO assignments(shift_id, member_id, assignment_role, status, "
            "created_at, updated_at) VALUES (?, ?, ?, 'assigned', ?, ?)",
            (shift["id"], member["id"], clean_role, stamp, stamp),
            {"shift": shift["code"], "member": member["code"], "role": clean_role},
        )
    return {
        "id": new_id,
        "shift_code": shift["code"],
        "member_code": member["code"],
        "assignment_role": clean_role,
        "status": "assigned",
    }


def set_assignment_status(
    store: Store, actor: str, *, shift_code: str, member_code: str, status: str
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.ASSIGNMENT_STATUSES)
    with store.write_transaction():
        shift = get_shift(store.conn, shift_code)
        member = members.get_member(store.conn, member_code)
        row = store.conn.execute(
            "SELECT * FROM assignments WHERE shift_id = ? AND member_id = ?",
            (shift["id"], member["id"]),
        ).fetchone()
        if row is None:
            raise NotFoundError(
                f"member {member['code']} is not assigned to shift {shift['code']}",
                code="assignment_not_found",
            )
        if row["status"] == clean_status:
            raise ValidationError(f"assignment is already {clean_status}", code="no_changes")
        store.conn.execute(
            "UPDATE assignments SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), row["id"]),
        )
        store.audit(
            actor,
            "status",
            "assignment",
            int(row["id"]),
            {"shift": shift["code"], "member": member["code"], "to": clean_status},
        )
        role = str(row["assignment_role"])
    return {
        "shift_code": shift["code"],
        "member_code": member["code"],
        "assignment_role": role,
        "status": clean_status,
    }


def shift_roster(conn: sqlite3.Connection, shift_code: str) -> list[dict[str, object]]:
    shift = get_shift(conn, shift_code)
    rows = conn.execute(
        "SELECT m.code AS member_code, m.name AS member_name, a.assignment_role, a.status "
        "FROM assignments a JOIN members m ON m.id = a.member_id "
        "WHERE a.shift_id = ? ORDER BY a.assignment_role, m.code",
        (shift["id"],),
    ).fetchall()
    return [dict(row) for row in rows]
