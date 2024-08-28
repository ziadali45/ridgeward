"""Kids club enrolment creation: age, seat, and price snapshot.

Split from ``kids_enrolments``, which keeps the enrolment
register reads. Enrolling checks the child's exact age in
whole calendar months on the session date against the
programme bounds and the room's age band, books only into a
room with a seat left that day, refuses a second live
enrolment for the same child, and snapshots price, sibling
discount, session window, and late rate so later repricing
never rewrites a sold day.
"""

from __future__ import annotations

from ridgeward.kids_common import (
    ConflictError,
    ValidationError,
    age_months,
    band_for_age,
    clean_day,
    clean_person,
    dc,
    enrolled_children,
    records,
    timeutil,
    validation,
)
from ridgeward.kids_enrolments import get_enrolment
from ridgeward.kids_money import enrolment_money
from ridgeward.kids_programmes import require_active_programme
from ridgeward.kids_rooms import require_bookable_room
from ridgeward.store import Store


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


def _sibling_count(conn: records.Connection, guardian: str, day_text: str) -> int:
    """Live enrolments of one guardian already booked that day."""
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM kids_enrolments WHERE lower(guardian_name) = lower(?) "
        "AND session_date = ? AND status = 'enrolled'",
        (guardian, day_text),
    ).fetchone()
    return int(row["n"])


def _refuse_duplicate_child(
    conn: records.Connection, child: str, birth_text: str, day_text: str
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
        dc.create_coded(
            store,
            actor,
            table="kids_enrolments",
            entity="kids_enrolment",
            label="kids enrolment",
            duplicate_code="duplicate_enrolment_code",
            code=clean_code,
            columns=(
                "code programme_id room_id child_name birth_date session_date age_months "
                "guardian_name guardian_contact allergies medical_notes status "
                "price_cents discount_pct discount_cents total_cents start_minute "
                "end_minute late_fee_cents notes "
            ),
            literals={"status": "enrolled"},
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
                dc.clean_notes(notes),
            ),
        )
    return get_enrolment(store.conn, clean_code)
