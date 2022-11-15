"""Kids club enrolments: one child, one programme, one day.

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

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.kids_common import (
    age_months,
    band_for_age,
    cancellation_terms,
    clean_day,
    clean_notes,
    clean_person,
    create_coded,
    enrolled_children,
    enrolment_money,
    moment,
    require_reason,
    window_rows,
)
from ridgeward.kids_programmes import get_programme, require_active_programme
from ridgeward.kids_rooms import get_room, require_bookable_room
from ridgeward.store import Store
from ridgeward.vocab_kids import ENROLMENT_STATUSES, PICKUP_RELATIONSHIPS, PICKUP_STATUSES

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
_ENROLMENT_FIELDS_TEXT = (
    "id code programme_code programme_kind room_code age_band child_name "
    "birth_date session_date age_months guardian_name guardian_contact "
    "allergies medical_notes status price_cents discount_pct discount_cents "
    "total_cents start_minute end_minute late_fee_cents "
    "cancellation_fee_cents refund_cents cancel_reason cancelled_at "
    "pickups_count attendance_status notes"
)
_ENROLMENT_FIELDS: tuple[str, ...] = tuple(_ENROLMENT_FIELDS_TEXT.split())

get_enrolment = records.code_getter(
    _ENROLMENT_SELECT + "WHERE e.code = ?",
    _ENROLMENT_FIELDS,
    "kids enrolment",
    "enrolment_not_found",
)


def _check_age(programme: dict[str, object], room: dict[str, object], months: int) -> None:
    """Exact age against programme bounds and the room's band."""
    youngest = int(str(programme["min_age_months"]))
    oldest = int(str(programme["max_age_months"]))
    if not youngest <= months <= oldest:
        raise ConflictError(
            f"child is {months} months on the session date; programme "
            f"{programme['code']} takes {youngest} to {oldest} months",
            code="age_out_of_bounds",
        )
    band = band_for_age(months)
    if band != room["age_band"]:
        raise ConflictError(
            f"child is {months} months ({band or 'outside every band'}); room "
            f"{room['code']} serves the {room['age_band']} band",
            code="age_band_mismatch",
        )


def _sibling_count(conn: sqlite3.Connection, guardian: str, day_text: str) -> int:
    """Live enrolments of one guardian already booked that day."""
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM kids_enrolments WHERE lower(guardian_name) = lower(?) "
        "AND session_date = ? AND status = 'enrolled'",
        (guardian, day_text),
    ).fetchone()
    return int(row["n"])


def _refuse_duplicate_child(
    conn: sqlite3.Connection, child: str, birth_text: str, day_text: str
) -> None:
    """One live enrolment per child per day, however it is spelled."""
    row = conn.execute(
        "SELECT code FROM kids_enrolments WHERE lower(child_name) = lower(?) "
        "AND birth_date = ? AND session_date = ? AND status = 'enrolled'",
        (child, birth_text, day_text),
    ).fetchone()
    if row is not None:
        raise ConflictError(
            f"child already holds live enrolment {row['code']} on {day_text}",
            code="duplicate_enrolment",
        )


def create_enrolment(
    store: Store,
    actor: str,
    *,
    code: str,
    programme_code: str,
    room_code: str,
    child_name: str,
    birth_date: str,
    session_date: str,
    guardian_name: str,
    guardian_contact: str = "",
    allergies: str = "",
    medical_notes: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "enrolment code")
    child = clean_person(child_name, "child_name")
    guardian = clean_person(guardian_name, "guardian_name")
    birth = clean_day(birth_date, "birth_date")
    session = clean_day(session_date, "session_date")
    if birth >= session:
        raise ValidationError("birth_date must be before session_date", code="birth_date_invalid")
    months = age_months(birth, session)
    contact = validation.optional_text(guardian_contact, "guardian_contact", max_length=120)
    clean_allergies = validation.optional_text(allergies, "allergies", max_length=300)
    clean_medical = validation.optional_text(medical_notes, "medical_notes", max_length=500)
    with store.write_transaction():
        programme = require_active_programme(store.conn, programme_code)
        room = require_bookable_room(store.conn, room_code)
        _check_age(programme, room, months)
        day_text = timeutil.format_date(session)
        booked = enrolled_children(store.conn, int(str(room["id"])), day_text)
        if booked >= int(str(room["capacity"])):
            raise ConflictError(
                f"room {room['code']} is full on {day_text}: "
                f"{booked} of {room['capacity']} seats enrolled",
                code="room_full",
            )
        _refuse_duplicate_child(store.conn, child, timeutil.format_date(birth), day_text)
        money = enrolment_money(
            int(str(programme["price_cents"])), _sibling_count(store.conn, guardian, day_text)
        )
        create_coded(
            store,
            actor,
            table="kids_enrolments",
            entity="kids_enrolment",
            label="kids enrolment",
            duplicate_code="duplicate_enrolment_code",
            code=clean_code,
            sql=(
                "INSERT INTO kids_enrolments(code, programme_id, room_id, child_name, "
                "birth_date, session_date, age_months, guardian_name, guardian_contact, "
                "allergies, medical_notes, status, price_cents, discount_pct, "
                "discount_cents, total_cents, start_minute, end_minute, late_fee_cents, "
                "notes, created_at, updated_at) VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'enrolled', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                programme["id"],
                room["id"],
                child,
                timeutil.format_date(birth),
                day_text,
                months,
                guardian,
                contact,
                clean_allergies,
                clean_medical,
                programme["price_cents"],
                money["discount_pct"],
                money["discount_cents"],
                money["total_cents"],
                programme["start_minute"],
                programme["end_minute"],
                programme["late_fee_cents"],
                clean_notes(notes),
            ),
        )
    return get_enrolment(store.conn, clean_code)


def list_enrolments(
    conn: sqlite3.Connection,
    *,
    programme_code: str | None = None,
    room_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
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


def cancel_enrolment(
    store: Store,
    actor: str,
    enrolment_code: str,
    *,
    reason: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Cancel on the exact day tier, reason required.

    Free at least a day ahead, half the total kept on the session
    day; a child already checked in cannot be cancelled out from
    under the room, and a past session cannot be cancelled at all.
    """
    clean_reason = require_reason(reason, "cancel an enrolment")
    cancelled_at = moment(at, "at")
    with store.write_transaction():
        enrolment = get_enrolment(store.conn, enrolment_code)
        if enrolment["status"] != "enrolled":
            raise ConflictError(
                f"enrolment {enrolment['code']} is already {enrolment['status']}",
                code="enrolment_not_live",
            )
        if enrolment["attendance_status"] is not None:
            raise ConflictError(
                f"enrolment {enrolment['code']} has checked in and cannot cancel",
                code="enrolment_checked_in",
            )
        session = timeutil.parse_stored_date(str(enrolment["session_date"]))
        if cancelled_at.date() > session:
            raise ConflictError(
                f"session {enrolment['session_date']} has passed; enrolment "
                f"{enrolment['code']} cannot cancel",
                code="cancellation_after_session",
            )
        terms = cancellation_terms(int(str(enrolment["total_cents"])), session, cancelled_at.date())
        store.conn.execute(
            "UPDATE kids_enrolments SET status = 'cancelled', "
            "cancellation_fee_cents = ?, refund_cents = ?, cancel_reason = ?, "
            "cancelled_at = ?, updated_at = ? WHERE id = ?",
            (
                terms["cancellation_fee_cents"],
                terms["refund_cents"],
                clean_reason,
                timeutil.format_datetime(cancelled_at),
                timeutil.now_stamp(),
                enrolment["id"],
            ),
        )
        store.audit(
            actor,
            "status",
            "kids_enrolment",
            int(str(enrolment["id"])),
            {
                "code": enrolment["code"],
                "from": "enrolled",
                "to": "cancelled",
                "reason": clean_reason,
                **terms,
            },
        )
    return get_enrolment(store.conn, enrolment_code)


_PICKUP_FIELDS_TEXT = "id enrolment_code name relationship phone status notes"
_PICKUP_FIELDS: tuple[str, ...] = tuple(_PICKUP_FIELDS_TEXT.split())
_PICKUP_SELECT = (
    "SELECT k.*, e.code AS enrolment_code FROM kids_pickups k "
    "JOIN kids_enrolments e ON e.id = k.enrolment_id "
)


def _pickup_row(conn: sqlite3.Connection, enrolment_pk: int, name: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        _PICKUP_SELECT + "WHERE k.enrolment_id = ? AND lower(k.name) = lower(?) ORDER BY k.id DESC",
        (enrolment_pk, name),
    ).fetchone()
    return row


def list_pickups(
    conn: sqlite3.Connection,
    enrolment_code: str,
    *,
    status: str | None = None,
) -> list[dict[str, object]]:
    """Authorised pickups on one enrolment, removed ones included."""
    enrolment = get_enrolment(conn, enrolment_code)
    clean_status = validation.optional_choice(status, "status", PICKUP_STATUSES)
    rows = conn.execute(
        _PICKUP_SELECT + "WHERE k.enrolment_id = ? AND (? IS NULL OR k.status = ?) "
        "ORDER BY k.name, k.id",
        (enrolment["id"], clean_status, clean_status),
    ).fetchall()
    return [records.row_dict(row, _PICKUP_FIELDS) for row in rows]


def add_pickup(
    store: Store,
    actor: str,
    *,
    enrolment_code: str,
    name: str,
    relationship: str = "other",
    phone: str = "",
    notes: str = "",
) -> dict[str, object]:
    """Authorise one more person to collect this child.

    The guardian is authorised by the enrolment itself, so naming
    them again is refused, as is a second active entry for one
    person; a removed pickup may be authorised afresh.
    """
    clean_name_pickup = clean_person(name, "name")
    clean_relationship = validation.require_choice(
        relationship, "relationship", PICKUP_RELATIONSHIPS
    )
    clean_phone = validation.optional_text(phone, "phone", max_length=40)
    with store.write_transaction():
        enrolment = get_enrolment(store.conn, enrolment_code)
        if enrolment["status"] != "enrolled":
            raise ConflictError(
                f"enrolment {enrolment['code']} is {enrolment['status']}; pickups cannot change",
                code="enrolment_not_live",
            )
        if clean_name_pickup.lower() == str(enrolment["guardian_name"]).lower():
            raise ConflictError(
                f"{clean_name_pickup} is the guardian and already authorised",
                code="pickup_is_guardian",
            )
        existing = _pickup_row(store.conn, int(str(enrolment["id"])), clean_name_pickup)
        if existing is not None and existing["status"] == "active":
            raise ConflictError(
                f"{clean_name_pickup} is already an authorised pickup for "
                f"enrolment {enrolment['code']}",
                code="duplicate_pickup",
            )
        stamp = timeutil.now_stamp()
        new_id = store.insert_audited(
            actor,
            "create",
            "kids_pickup",
            "INSERT INTO kids_pickups(enrolment_id, name, relationship, phone, "
            "status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                enrolment["id"],
                clean_name_pickup,
                clean_relationship,
                clean_phone,
                clean_notes(notes),
                stamp,
                stamp,
            ),
            {"enrolment": enrolment["code"], "name": clean_name_pickup},
        )
    row = store.conn.execute(_PICKUP_SELECT + "WHERE k.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _PICKUP_FIELDS)


def remove_pickup(
    store: Store,
    actor: str,
    *,
    enrolment_code: str,
    name: str,
    reason: str | None = None,
) -> dict[str, object]:
    """Withdraw one person's authority to collect this child.

    Removal bites at once: the next check-out naming them is
    refused, even while the child is still in the room.
    """
    clean_name_pickup = clean_person(name, "name")
    clean_reason = require_reason(reason, "remove an authorised pickup")
    with store.write_transaction():
        enrolment = get_enrolment(store.conn, enrolment_code)
        row = _pickup_row(store.conn, int(str(enrolment["id"])), clean_name_pickup)
        if row is None or row["status"] != "active":
            raise ConflictError(
                f"{clean_name_pickup} is not an active authorised pickup for "
                f"enrolment {enrolment['code']}",
                code="pickup_not_authorised",
            )
        store.conn.execute(
            "UPDATE kids_pickups SET status = 'removed', updated_at = ? WHERE id = ?",
            (timeutil.now_stamp(), row["id"]),
        )
        store.audit(
            actor,
            "status",
            "kids_pickup",
            int(row["id"]),
            {
                "enrolment": enrolment["code"],
                "name": row["name"],
                "from": "active",
                "to": "removed",
                "reason": clean_reason,
            },
        )
        pickup_id = int(row["id"])
    removed = store.conn.execute(_PICKUP_SELECT + "WHERE k.id = ?", (pickup_id,)).fetchone()
    return records.row_dict(removed, _PICKUP_FIELDS)


def authorised_pickup(
    conn: sqlite3.Connection, enrolment: dict[str, object], name: str
) -> str | None:
    """The authorised spelling of a collector's name, or None.

    The guardian collects on the enrolment's own authority; anyone
    else must hold an active pickup entry. Matching trims and
    ignores case, and the stored spelling is what check-out
    records, so the register never carries a near-miss name.
    """
    candidate = name.strip()
    if candidate.lower() == str(enrolment["guardian_name"]).lower():
        return str(enrolment["guardian_name"])
    row = _pickup_row(conn, int(str(enrolment["id"])), candidate)
    if row is not None and row["status"] == "active":
        return str(row["name"])
    return None
