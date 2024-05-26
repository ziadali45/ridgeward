"""Shift assignments: rostering members onto shifts.

Split from shifts: assignment is the safety-critical write --
active member, required certifications on the shift date,
no overlapping roster entry -- while shift creation and
listing stay in shifts.
"""

from __future__ import annotations

from ridgeward import (
    member_certifications,
    members,
    records,
    roster,
    standdowns,
    timeutil,
    validation,
    vocab,
)
from ridgeward.errors import (
    CertificationError,
    ConflictError,
    NotFoundError,
    ScheduleConflictError,
    ValidationError,
)
from ridgeward.shifts import get_shift
from ridgeward.store import Store


def assign_member(
    store: Store, actor: str, *, shift_code: str, member_code: str, assignment_role: str
) -> dict[str, object]:
    clean_role = validation.require_choice(
        assignment_role, "assignment_role", vocab.ASSIGNMENT_ROLES
    )
    with store.write_transaction():
        shift = get_shift(store.conn, shift_code)
        if shift["status"] in ("cancelled", "completed"):
            raise ConflictError(
                f"shift {shift['code']} is {shift['status']} and takes no assignments",
                code="shift_not_assignable",
            )
        member = members.active_member(store.conn, member_code, "member")
        shift_date = timeutil.parse_stored_datetime(str(shift["starts_at"])).date()
        held = member_certifications.valid_certification_kinds(
            store.conn, records.record_id(member), shift_date
        )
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
        new_id = store.insert_stamped(
            actor,
            "assign",
            "assignment",
            "INSERT INTO assignments(shift_id, member_id, assignment_role, status, "
            "created_at, updated_at) VALUES (?, ?, ?, 'assigned', ?, ?)",
            (shift["id"], member["id"], clean_role),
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
        store.execute_audited(
            actor,
            "status",
            "assignment",
            int(row["id"]),
            "UPDATE assignments SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), row["id"]),
            {"shift": shift["code"], "member": member["code"], "to": clean_status},
        )
        role = str(row["assignment_role"])
    return {
        "shift_code": shift["code"],
        "member_code": member["code"],
        "assignment_role": role,
        "status": clean_status,
    }


def shift_roster(conn: records.Connection, shift_code: str) -> list[dict[str, object]]:
    shift = get_shift(conn, shift_code)
    rows = conn.execute(
        "SELECT m.code AS member_code, m.name AS member_name, a.assignment_role, a.status "
        "FROM assignments a JOIN members m ON m.id = a.member_id "
        "WHERE a.shift_id = ? ORDER BY a.assignment_role, m.code",
        (shift["id"],),
    ).fetchall()
    return [dict(row) for row in rows]
