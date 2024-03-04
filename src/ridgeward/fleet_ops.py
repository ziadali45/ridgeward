"""Fleet operator licences.

Wear measurements live in ``fleet_wear`` and timed operator
assignments in ``fleet_assignments``. Operator licences bind
one member to one vehicle kind inside a validity window, and
the licensed-operator check assignments rely on lives here
with the licence register it reads.
"""

from __future__ import annotations

from ridgeward import members, records, timeutil, validation, vocab_fleet
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_LICENCE_SELECT = (
    "SELECT l.*, m.code AS member_code FROM fleet_licences l JOIN members m ON m.id = l.member_id "
)
_LICENCE_FIELDS = (
    "id",
    "code",
    "member_code",
    "vehicle_kind",
    "licence_number",
    "issued_on",
    "expires_on",
    "status",
    "notes",
)


def create_licence(
    store: Store,
    actor: str,
    *,
    code: str,
    member_code: str,
    vehicle_kind: str,
    licence_number: str,
    issued_on: str,
    expires_on: str,
    notes: str = "",
) -> dict[str, object]:
    from ridgeward import vocab

    clean_code = validation.require_code(code, "licence code")
    clean_kind = validation.require_choice(vehicle_kind, "vehicle_kind", vocab.VEHICLE_KINDS)
    clean_number = validation.require_text(licence_number, "licence_number", max_length=60)
    issued = timeutil.parse_date(issued_on, "issued_on")
    expires = timeutil.parse_date(expires_on, "expires_on")
    if expires <= issued:
        raise ValidationError(
            f"expires_on {expires_on} must follow issued_on {issued_on}",
            code="licence_window_backwards",
        )
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        member_pk = members.active_member_id(store.conn, member_code, "operator")
        duplicate = store.conn.execute(
            "SELECT code FROM fleet_licences WHERE member_id = ? AND vehicle_kind = ? "
            "AND status = 'active' AND expires_on >= ? AND issued_on <= ?",
            (
                member_pk,
                clean_kind,
                timeutil.format_date(issued),
                timeutil.format_date(expires),
            ),
        ).fetchone()
        if duplicate is not None:
            raise ConflictError(
                f"member {member_code} already holds active {clean_kind} "
                f"licence {duplicate['code']} over that window",
                code="duplicate_licence",
            )
        records.ensure_code_available(
            store.conn,
            "fleet_licences",
            clean_code,
            label="licence",
            error_code="duplicate_licence_code",
        )
        stamp = timeutil.now_stamp()
        store.insert_audited(
            actor,
            "create",
            "fleet_licence",
            "INSERT INTO fleet_licences(code, member_id, vehicle_kind, licence_number, "
            "issued_on, expires_on, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                clean_code,
                member_pk,
                clean_kind,
                clean_number,
                timeutil.format_date(issued),
                timeutil.format_date(expires),
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "member": member_code, "vehicle_kind": clean_kind},
        )
    row = records.fetch_by_code(
        store.conn, _LICENCE_SELECT + "WHERE l.code = ?", clean_code, "licence", "licence_not_found"
    )
    return records.row_dict(row, _LICENCE_FIELDS)


def list_licences(
    conn: records.Connection,
    *,
    member_code: str | None = None,
    vehicle_kind: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    from ridgeward import vocab

    clean_kind = validation.optional_choice(vehicle_kind, "vehicle_kind", vocab.VEHICLE_KINDS)
    clean_status = validation.optional_choice(status, "status", vocab_fleet.LICENCE_STATUSES)
    member_pk = members.member_id(conn, member_code) if member_code else None
    rows = conn.execute(
        _LICENCE_SELECT
        + "WHERE (? IS NULL OR l.member_id = ?) AND (? IS NULL OR l.vehicle_kind = ?) "
        "AND (? IS NULL OR l.status = ?) ORDER BY m.code, l.vehicle_kind, l.code",
        (member_pk, member_pk, clean_kind, clean_kind, clean_status, clean_status),
    ).fetchall()
    return [records.row_dict(row, _LICENCE_FIELDS) for row in rows]


def licensed_operator(
    conn: records.Connection, member_code: str, vehicle_kind: str, on_day: object
) -> dict[str, object]:
    """An active member holding a licence for the kind on that day."""
    member = members.active_member(conn, member_code, "operator")
    row = conn.execute(
        "SELECT code FROM fleet_licences WHERE member_id = ? AND vehicle_kind = ? "
        "AND status = 'active' AND issued_on <= ? AND expires_on >= ?",
        (member["id"], vehicle_kind, on_day, on_day),
    ).fetchone()
    if row is None:
        raise ConflictError(
            f"operator {member_code} holds no active {vehicle_kind} licence on {on_day}",
            code="operator_not_licensed",
        )
    return member
