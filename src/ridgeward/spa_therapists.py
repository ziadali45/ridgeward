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

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.errors import ConflictError
from ridgeward.register_lists import listing, set_filter
from ridgeward.spa_common import (
    creator,
    updater,
)
from ridgeward.stem_registers import unique_member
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
    therapist["qualifications"] = dc.stored_list(row["qualifications"])
    return therapist


get_therapist = dc.mapped_getter(
    _THERAPIST_SELECT + "WHERE th.code = ?", "spa therapist", "therapist_not_found", _therapist_dict
)


create_therapist = creator(
    "therapist",
    get_therapist,
    (
        ("code", validation.code_field("therapist code")),
        ("qualifications", QUALIFICATIONS, ()),
        (
            "turnaround_minutes",
            validation.bounded("turnaround_minutes", MAX_TURNAROUND_MINUTES),
            DEFAULT_TURNAROUND_MINUTES,
        ),
        ("member_code", None),
        ("notes", dc.clean_notes, ""),
    ),
    "code member_id qualifications turnaround_minutes status notes",
    literals={"status": "active"},
    prepare=unique_member(
        "spa_therapists",
        "spa therapist",
        "therapist_not_active",
        "duplicate_therapist_member",
        "therapist",
    ),
)


list_therapists = listing(
    _THERAPIST_SELECT,
    _THERAPIST_FIELDS,
    (("status", "th.status", THERAPIST_STATUSES),),
    search_columns=("th.code", "m.code", "m.name"),
    mapper=_therapist_dict,
    postprocess=set_filter("qualifications", "qualification", QUALIFICATIONS),
    extra_defaults={"qualification": None},
)


update_therapist = updater(
    "therapist",
    get_therapist,
    (
        ("turnaround_minutes", validation.bounded("turnaround_minutes", MAX_TURNAROUND_MINUTES)),
        ("status", validation.choice("status", THERAPIST_STATUSES)),
        ("notes", dc.clean_notes),
    ),
    THERAPIST_TRANSITIONS,
    "spa therapist",
    set_fields=(("qualifications", QUALIFICATIONS),),
)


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
