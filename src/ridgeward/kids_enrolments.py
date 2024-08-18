"""Kids club enrolment register: one child, one programme, one day.

Creation lives in ``kids_enrolment_create``; this module states
what an enrolment row looks like when read back and lists a
day's enrolments for the desk.

Enrolling checks the child's exact age in whole calendar months
on the session date against the programme bounds and the room's
age band, books only into a room with a seat left that day, and
snapshots price, sibling discount, session window, and late rate
so later repricing never rewrites a sold day. The sibling
discount is earned by live enrolments of the same guardian on
the same day already on the books. Allergies and medical notes
ride on the enrolment where carers read them at check-in.
"""

from __future__ import annotations

from ridgeward.kids_common import (
    records,
    validation,
    window_rows,
)
from ridgeward.kids_programmes import get_programme
from ridgeward.kids_rooms import get_room
from ridgeward.vocab_kids import ENROLMENT_STATUSES

_ENROLMENT_SELECT = (
    "SELECT e.*, p.code AS programme_code, p.kind AS programme_kind, "
    "r.code AS room_code, r.age_band AS age_band, "
    "(SELECT COUNT(*) FROM kids_pickups k WHERE k.enrolment_id = e.id "
    "AND k.status = 'active') AS pickups_count, "
    "(SELECT a.status FROM kids_attendance a WHERE a.enrolment_id = e.id) "
    "AS attendance_status "
    "FROM kids_enrolments e "
    "JOIN kids_programmes p ON p.id = e.programme_id "
    "JOIN kids_rooms r ON r.id = e.room_id "
)
_ENROLMENT_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code programme_code programme_kind room_code age_band child_name "
    "birth_date session_date age_months guardian_name guardian_contact "
    "allergies medical_notes status price_cents discount_pct discount_cents "
    "total_cents start_minute end_minute late_fee_cents "
    "cancellation_fee_cents refund_cents cancel_reason cancelled_at "
    "pickups_count attendance_status notes"
)

get_enrolment = records.code_getter(
    _ENROLMENT_SELECT + "WHERE e.code = ?",
    _ENROLMENT_FIELDS,
    "kids enrolment",
    "enrolment_not_found",
)


def list_enrolments(
    conn: records.Connection, *, programme_code: str | None = None, room_code: str | None = None,
    status: str | None = None, from_on: str | None = None, to_on: str | None = None,
    search: str | None = None
) -> list[dict[str, object]]:
    programme_filter = (
        int(str(get_programme(conn, programme_code)["id"])) if programme_code else None
    )
    room_filter = int(str(get_room(conn, room_code)["id"])) if room_code else None
    rows = window_rows(
        conn,
        _ENROLMENT_SELECT,
        equals=(
            ("e.programme_id", programme_filter),
            ("e.room_id", room_filter),
            ("e.status", validation.optional_choice(status, "status", ENROLMENT_STATUSES)),
        ),
        date_column="e.session_date",
        from_on=from_on,
        to_on=to_on,
        order_by="e.session_date, e.code",
        search=search,
        search_columns=("e.code", "e.child_name", "e.guardian_name"),
    )
    return [records.row_dict(row, _ENROLMENT_FIELDS) for row in rows]
