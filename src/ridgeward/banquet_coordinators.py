"""Banquet coordinators: member-linked, specialised, accountable.

A coordinator is one active member with a set of specialties
(weddings, corporate, ceremony, catering, vendors, timeline)
who owns an event's vendors and timeline on the day. One member
holds at most one coordinator record. Leave and retirement stop
new assignments and block confirmation of enquiries still
naming them -- confirmation re-checks the coordinator and the
member -- while events already recorded stay as history.
Specialties are stored in vocabulary order; an unknown value
or a repeat is refused rather than silently cleaned up.
"""

from __future__ import annotations

import sqlite3

from ridgeward import members, records, validation
from ridgeward.banquet_common import apply_updates, clean_notes, clean_set, register, stored_list
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.vocab_banquet import (
    COORDINATOR_SPECIALTIES,
    COORDINATOR_STATUSES,
    COORDINATOR_TRANSITIONS,
)

_COORDINATOR_SELECT = (
    "SELECT c.*, m.code AS member_code, m.name AS member_name, "
    "m.status AS member_status, "
    "(SELECT COUNT(*) FROM banquet_bookings b WHERE b.coordinator_id = c.id) "
    "AS bookings_count, "
    "(SELECT COUNT(*) FROM banquet_bookings b WHERE b.coordinator_id = c.id "
    "AND b.status IN ('enquiry', 'confirmed')) AS live_bookings, "
    "(SELECT COALESCE(SUM(b.guests), 0) FROM banquet_bookings b "
    "WHERE b.coordinator_id = c.id AND b.status IN ('enquiry', 'confirmed')) "
    "AS live_guests, "
    "(SELECT COUNT(*) FROM banquet_milestones ms "
    "JOIN banquet_bookings b ON b.id = ms.booking_id "
    "WHERE b.coordinator_id = c.id AND ms.completed_at IS NULL) AS open_milestones "
    "FROM banquet_coordinators c JOIN members m ON m.id = c.member_id "
)
_COORDINATOR_FIELDS_TEXT = (
    "id code member_code member_name member_status status "
    "bookings_count live_bookings live_guests open_milestones notes"
)
_COORDINATOR_FIELDS: tuple[str, ...] = tuple(_COORDINATOR_FIELDS_TEXT.split())


def _coordinator_dict(row: sqlite3.Row) -> dict[str, object]:
    coordinator = records.row_dict(row, _COORDINATOR_FIELDS)
    coordinator["specialties"] = stored_list(row["specialties"])
    return coordinator


get_coordinator = mapped_getter(
    _COORDINATOR_SELECT + "WHERE c.code = ?",
    "banquet coordinator",
    "coordinator_not_found",
    _coordinator_dict,
)


def create_coordinator(
    store: Store,
    actor: str,
    *,
    code: str,
    member_code: str,
    specialties: tuple[str, ...] = (),
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "coordinator code")
    clean_specialties = clean_set(specialties, "specialties", COORDINATOR_SPECIALTIES)
    with store.write_transaction():
        member = members.active_member(
            store.conn, member_code, "banquet coordinator", error_code="coordinator_not_active"
        )
        existing = store.conn.execute(
            "SELECT code FROM banquet_coordinators WHERE member_id = ?",
            (records.record_id(member),),
        ).fetchone()
        if existing is not None:
            raise ConflictError(
                f"member {member['code']} is already coordinator {existing['code']}",
                code="duplicate_coordinator_member",
            )
        register(
            store,
            actor,
            "coordinator",
            clean_code,
            sql=(
                "INSERT INTO banquet_coordinators(code, member_id, specialties, "
                "status, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, 'active', ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(member),
                clean_specialties,
                clean_notes(notes),
            ),
        )
    return get_coordinator(store.conn, clean_code)


def list_coordinators(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    specialty: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    rows = records.filtered_rows(
        conn,
        _COORDINATOR_SELECT,
        _COORDINATOR_FIELDS,
        (("c.status", validation.optional_choice(status, "status", COORDINATOR_STATUSES)),),
        search_pattern=validation.search_pattern(search),
        search_columns=("c.code", "m.code", "m.name"),
        order_by="c.code",
        mapper=_coordinator_dict,
    )
    wanted = validation.optional_choice(specialty, "specialty", COORDINATOR_SPECIALTIES)
    if wanted is None:
        return rows
    return [
        row
        for row in rows
        if isinstance(row["specialties"], list) and wanted in row["specialties"]
    ]


def update_coordinator(
    store: Store,
    actor: str,
    coordinator_code: str,
    *,
    specialties: tuple[str, ...] | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Respecialise a coordinator, or move their status.

    The member link is identity: a coordinator record does not
    change hands by update. Leave and retirement never rewrite
    existing bookings, but confirmation of an enquiry naming
    them will then be refused -- that is what earned
    confirmation means. Retiring is terminal.
    """
    updates = validation.collect_updates(
        ("status", status, validation.choice("status", COORDINATOR_STATUSES)),
        ("notes", notes, clean_notes),
    )
    if specialties is not None:
        updates["specialties"] = clean_set(specialties, "specialties", COORDINATOR_SPECIALTIES)
    with store.write_transaction():
        coordinator = get_coordinator(store.conn, coordinator_code)
        comparable = dict(coordinator)
        stored = coordinator["specialties"]
        comparable["specialties"] = ",".join(stored) if isinstance(stored, list) else ""
        new_status = updates.get("status")
        if isinstance(new_status, str) and new_status != coordinator["status"]:
            records.require_transition(
                COORDINATOR_TRANSITIONS, coordinator, new_status, "banquet coordinator"
            )
        apply_updates(
            store,
            actor,
            table="banquet_coordinators",
            entity="banquet_coordinator",
            record=comparable,
            updates=updates,
        )
    return get_coordinator(store.conn, coordinator_code)


def require_active_coordinator(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A coordinator who may own an event: record and member active.

    Checked at assignment and again at confirmation, so leave
    or retirement between the two blocks the earned state.
    """
    coordinator = get_coordinator(conn, code)
    if coordinator["status"] != "active" or coordinator["member_status"] != "active":
        raise ConflictError(
            f"coordinator {coordinator['code']} is {coordinator['status']} "
            f"(member {coordinator['member_status']}), not active",
            code="coordinator_not_active",
        )
    return coordinator
