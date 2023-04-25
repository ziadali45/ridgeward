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

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.banquet_common import (
    creator,
    updater,
)
from ridgeward.errors import ConflictError
from ridgeward.register_lists import listing, set_filter
from ridgeward.stem_registers import unique_member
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
    coordinator["specialties"] = dc.stored_list(row["specialties"])
    return coordinator


get_coordinator = dc.mapped_getter(
    _COORDINATOR_SELECT + "WHERE c.code = ?",
    "banquet coordinator",
    "coordinator_not_found",
    _coordinator_dict,
)


create_coordinator = creator(
    "coordinator",
    get_coordinator,
    (
        ("code", validation.code_field("coordinator code")),
        ("specialties", COORDINATOR_SPECIALTIES, ()),
        ("member_code", None),
        ("notes", dc.clean_notes, ""),
    ),
    "code member_id specialties status notes",
    literals={"status": "active"},
    prepare=unique_member(
        "banquet_coordinators",
        "banquet coordinator",
        "coordinator_not_active",
        "duplicate_coordinator_member",
        "coordinator",
    ),
)


list_coordinators = listing(
    _COORDINATOR_SELECT,
    _COORDINATOR_FIELDS,
    (("status", "c.status", COORDINATOR_STATUSES),),
    search_columns=("c.code", "m.code", "m.name"),
    mapper=_coordinator_dict,
    postprocess=set_filter("specialties", "specialty", COORDINATOR_SPECIALTIES),
    extra_defaults={"specialty": None},
)


update_coordinator = updater(
    "coordinator",
    get_coordinator,
    (("status", validation.choice("status", COORDINATOR_STATUSES)), ("notes", dc.clean_notes)),
    COORDINATOR_TRANSITIONS,
    "banquet coordinator",
    set_fields=(("specialties", COORDINATOR_SPECIALTIES),),
)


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
