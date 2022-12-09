"""Spa therapists: member-linked, qualified, buffered.

A therapist is one active member with a set of qualifications
(massage, facial, hydrotherapy, nail, body wrap, aromatherapy,
physiotherapy) and an exact turnaround buffer in minutes that
stays occupied after every treatment for cleaning and notes.
One member holds at most one therapist record. Leave and
retirement stop new bookings and block confirmation of existing
ones -- confirmation re-checks the therapist and the member --
while shifts and bookings already recorded stay as history.
Qualifications are stored in vocabulary order; an unknown value
or a repeat is refused rather than silently cleaned up.
"""

from __future__ import annotations

import sqlite3

from ridgeward import members, records, validation
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError
from ridgeward.spa_common import apply_updates, clean_notes, clean_set, register, stored_list
from ridgeward.store import Store
from ridgeward.vocab_spa import (
    DEFAULT_TURNAROUND_MINUTES,
    MAX_TURNAROUND_MINUTES,
    QUALIFICATIONS,
    THERAPIST_STATUSES,
    THERAPIST_TRANSITIONS,
)

_THERAPIST_SELECT = (
    "SELECT th.*, m.code AS member_code, m.name AS member_name, "
    "m.status AS member_status, "
    "(SELECT COUNT(*) FROM spa_shifts s WHERE s.therapist_id = th.id) "
    "AS shifts_count, "
    "(SELECT COUNT(*) FROM spa_bookings b WHERE b.therapist_id = th.id) "
    "AS bookings_count, "
    "(SELECT COUNT(*) FROM spa_bookings b WHERE b.therapist_id = th.id "
    "AND b.status IN ('booked', 'confirmed')) AS live_bookings, "
    "(SELECT COALESCE(SUM(b.duration_minutes), 0) FROM spa_bookings b "
    "WHERE b.therapist_id = th.id "
    "AND b.status IN ('booked', 'confirmed', 'completed')) AS booked_minutes "
    "FROM spa_therapists th JOIN members m ON m.id = th.member_id "
)
_THERAPIST_FIELDS_TEXT = (
    "id code member_code member_name member_status turnaround_minutes "
    "status shifts_count bookings_count live_bookings booked_minutes notes"
)
_THERAPIST_FIELDS: tuple[str, ...] = tuple(_THERAPIST_FIELDS_TEXT.split())


def _therapist_dict(row: sqlite3.Row) -> dict[str, object]:
    therapist = records.row_dict(row, _THERAPIST_FIELDS)
    therapist["qualifications"] = stored_list(row["qualifications"])
    return therapist


get_therapist = mapped_getter(
    _THERAPIST_SELECT + "WHERE th.code = ?", "spa therapist", "therapist_not_found", _therapist_dict
)


def create_therapist(
    store: Store,
    actor: str,
    *,
    code: str,
    member_code: str,
    qualifications: tuple[str, ...] = (),
    turnaround_minutes: int = DEFAULT_TURNAROUND_MINUTES,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "therapist code")
    clean_qualifications = clean_set(qualifications, "qualifications", QUALIFICATIONS)
    buffer = validation.require_int(
        turnaround_minutes, "turnaround_minutes", minimum=0, maximum=MAX_TURNAROUND_MINUTES
    )
    with store.write_transaction():
        member = members.active_member(
            store.conn, member_code, "spa therapist", error_code="therapist_not_active"
        )
        existing = store.conn.execute(
            "SELECT code FROM spa_therapists WHERE member_id = ?", (records.record_id(member),)
        ).fetchone()
        if existing is not None:
            raise ConflictError(
                f"member {member['code']} is already therapist {existing['code']}",
                code="duplicate_therapist_member",
            )
        register(
            store,
            actor,
            "therapist",
            clean_code,
            sql=(
                "INSERT INTO spa_therapists(code, member_id, qualifications, "
                "turnaround_minutes, status, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'active', ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(member),
                clean_qualifications,
                buffer,
                clean_notes(notes),
            ),
        )
    return get_therapist(store.conn, clean_code)


def list_therapists(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    qualification: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    rows = records.filtered_rows(
        conn,
        _THERAPIST_SELECT,
        _THERAPIST_FIELDS,
        (("th.status", validation.optional_choice(status, "status", THERAPIST_STATUSES)),),
        search_pattern=validation.search_pattern(search),
        search_columns=("th.code", "m.code", "m.name"),
        order_by="th.code",
        mapper=_therapist_dict,
    )
    wanted = validation.optional_choice(qualification, "qualification", QUALIFICATIONS)
    if wanted is None:
        return rows
    return [
        row
        for row in rows
        if isinstance(row["qualifications"], list) and wanted in row["qualifications"]
    ]


def update_therapist(
    store: Store,
    actor: str,
    therapist_code: str,
    *,
    qualifications: tuple[str, ...] | None = None,
    turnaround_minutes: int | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Requalify a therapist, retune the buffer, or move status.

    The member link is identity: a therapist record does not
    change hands by update. Removing a qualification never
    rewrites existing bookings, but confirmation of a booking
    whose treatment needs it will then be refused -- that is
    what earned confirmation means. Retiring is terminal.
    """
    updates = validation.collect_updates(
        (
            "turnaround_minutes",
            turnaround_minutes,
            validation.bounded("turnaround_minutes", MAX_TURNAROUND_MINUTES),
        ),
        ("status", status, validation.choice("status", THERAPIST_STATUSES)),
        ("notes", notes, clean_notes),
    )
    if qualifications is not None:
        updates["qualifications"] = clean_set(qualifications, "qualifications", QUALIFICATIONS)
    with store.write_transaction():
        therapist = get_therapist(store.conn, therapist_code)
        comparable = dict(therapist)
        stored = therapist["qualifications"]
        comparable["qualifications"] = ",".join(stored) if isinstance(stored, list) else ""
        new_status = updates.get("status")
        if isinstance(new_status, str) and new_status != therapist["status"]:
            records.require_transition(
                THERAPIST_TRANSITIONS,
                str(therapist["status"]),
                new_status,
                "spa therapist",
                str(therapist["code"]),
            )
        apply_updates(
            store,
            actor,
            table="spa_therapists",
            entity="spa_therapist",
            record=comparable,
            updates=updates,
        )
    return get_therapist(store.conn, therapist_code)


def require_bookable_therapist(
    conn: sqlite3.Connection, code: str, qualification: str
) -> dict[str, object]:
    """A therapist who may take a treatment: active and qualified.

    Both the therapist record and the linked member must be
    active, and the qualification the treatment requires must
    be held. Checked at booking and again at confirmation, so
    leave, retirement, or a removed qualification between the
    two blocks the earned state.
    """
    therapist = get_therapist(conn, code)
    if therapist["status"] != "active" or therapist["member_status"] != "active":
        raise ConflictError(
            f"therapist {therapist['code']} is {therapist['status']} "
            f"(member {therapist['member_status']}), not active",
            code="therapist_not_active",
        )
    held = therapist["qualifications"]
    if not isinstance(held, list) or qualification not in held:
        raise ConflictError(
            f"therapist {therapist['code']} lacks the {qualification} "
            "qualification this treatment requires",
            code="therapist_not_qualified",
        )
    return therapist
