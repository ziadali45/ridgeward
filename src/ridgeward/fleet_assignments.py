"""Fleet operator assignments: licensed operators on vehicles.

Split from fleet_ops, which keeps operator licences. An
assignment puts a licensed operator on an in-service vehicle
for a timed window and refuses any overlap for the operator
or the vehicle, so nobody and no machine is ever in two
places at once; the licence check itself stays with licences.
"""

from __future__ import annotations

from ridgeward import fleet, members, records, timeutil, validation, vocab_fleet
from ridgeward import fleet_common as fc
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.fleet_ops import licensed_operator
from ridgeward.store import Store

_ASSIGN_SELECT = (
    "SELECT a.*, v.code AS vehicle_code, m.code AS member_code "
    "FROM fleet_operator_assignments a "
    "JOIN vehicles v ON v.id = a.vehicle_id JOIN members m ON m.id = a.member_id "
)
_ASSIGN_FIELDS = (
    "id",
    "code",
    "vehicle_code",
    "member_code",
    "starts_at",
    "ends_at",
    "purpose",
    "status",
    "notes",
)


def _assign_view(row: records.Row) -> dict[str, object]:
    entry = records.row_dict(row, _ASSIGN_FIELDS)
    start = timeutil.parse_stored_datetime(str(row["starts_at"]))
    end = timeutil.parse_stored_datetime(str(row["ends_at"]))
    entry["duration_minutes"] = int((end - start).total_seconds()) // 60
    return entry


def assign_operator(
    store: Store,
    actor: str,
    *,
    code: str,
    vehicle_code: str,
    member_code: str,
    starts_at: str,
    ends_at: str,
    purpose: str = "",
    notes: str = "",
) -> dict[str, object]:
    """Put a licensed operator on an in-service vehicle, no overlaps.

    The licence must cover the assignment start day for the
    vehicle's kind, the vehicle must be in service, and neither
    the operator nor the vehicle may already hold a live
    assignment overlapping the window (touching endpoints is a
    handover, not an overlap).
    """
    clean_code = validation.require_code(code, "assignment code")
    start = fc.clean_moment(starts_at, "starts_at")
    end = fc.clean_moment(ends_at, "ends_at")
    if end <= start:
        raise ValidationError(
            f"ends_at {ends_at} must follow starts_at {starts_at}",
            code="assignment_window_backwards",
        )
    if (end - start).total_seconds() > vocab_fleet.MAX_ASSIGNMENT_HOURS * 3600:
        raise ValidationError(
            f"assignment exceeds {vocab_fleet.MAX_ASSIGNMENT_HOURS} hours",
            code="assignment_too_long",
        )
    clean_purpose = validation.optional_text(purpose, "purpose", max_length=200)
    clean_notes = validation.optional_text(notes, "notes")
    start_text = timeutil.format_datetime(start)
    end_text = timeutil.format_datetime(end)
    with store.write_transaction():
        vehicle = fc.workshop_vehicle(store.conn, vehicle_code, "operator assignments")
        records.require_status(vehicle, "in_service", "vehicle", "vehicle_not_in_service")
        member = licensed_operator(
            store.conn, member_code, str(vehicle["kind"]), timeutil.format_date(start.date())
        )
        for column, pk, label, error_code in (
            ("member_id", member["id"], f"operator {member_code}", "operator_overlap"),
            ("vehicle_id", vehicle["id"], f"vehicle {vehicle['code']}", "vehicle_overlap"),
        ):
            clash = store.conn.execute(
                f"SELECT code FROM fleet_operator_assignments WHERE {column} = ? "
                "AND status = 'assigned' AND starts_at < ? AND ends_at > ?",
                (pk, end_text, start_text),
            ).fetchone()
            if clash is not None:
                raise ConflictError(
                    f"{label} already holds assignment {clash['code']} in that window",
                    code=error_code,
                )
        records.ensure_code_available(
            store.conn,
            "fleet_operator_assignments",
            clean_code,
            label="assignment",
            error_code="duplicate_assignment_code",
        )
        stamp = timeutil.now_stamp()
        store.insert_audited(
            actor,
            "create",
            "fleet_operator_assignment",
            "INSERT INTO fleet_operator_assignments(code, vehicle_id, member_id, "
            "starts_at, ends_at, purpose, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'assigned', ?, ?, ?)",
            (
                clean_code,
                vehicle["id"],
                member["id"],
                start_text,
                end_text,
                clean_purpose,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "vehicle": vehicle["code"], "member": member_code},
        )
    row = records.fetch_by_code(
        store.conn,
        _ASSIGN_SELECT + "WHERE a.code = ?",
        clean_code,
        "assignment",
        "assignment_not_found",
    )
    return _assign_view(row)


def list_assignments(
    conn: records.Connection,
    *,
    vehicle_code: str | None = None,
    member_code: str | None = None,
    status: str | None = None,
    on: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_fleet.ASSIGNMENT_STATUSES)
    day = timeutil.format_date(timeutil.parse_date(on, "on")) if on else None
    vehicle_pk = fc.num(fleet.get_vehicle(conn, vehicle_code), "id") if vehicle_code else None
    member_pk = members.member_id(conn, member_code) if member_code else None
    rows = conn.execute(
        _ASSIGN_SELECT + "WHERE (? IS NULL OR a.vehicle_id = ?) AND (? IS NULL OR a.member_id = ?) "
        "AND (? IS NULL OR a.status = ?) "
        "AND (? IS NULL OR (date(a.starts_at) <= ? AND date(a.ends_at) >= ?)) "
        "ORDER BY a.starts_at, a.code",
        (
            vehicle_pk,
            vehicle_pk,
            member_pk,
            member_pk,
            clean_status,
            clean_status,
            day,
            day,
            day,
        ),
    ).fetchall()
    return [_assign_view(row) for row in rows]
