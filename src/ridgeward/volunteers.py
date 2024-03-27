"""Volunteer patrol program: onboarding gates and hours.

A volunteer becomes active only with orientation and a signed waiver on
record; hours can only be logged for active volunteers, in bounded
daily amounts. Recognition tiers derive from total hours, never from a
hand-set flag.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_VOLUNTEER_FIELDS_TEXT = (
    "id code name email phone status joined_on orientation_on waiver_on emergency_contact notes"
)
_VOLUNTEER_FIELDS: tuple[str, ...] = tuple(_VOLUNTEER_FIELDS_TEXT.split())
_HOURS_SELECT = (
    "SELECT h.*, v.code AS volunteer_code, z.code AS zone_code FROM volunteer_hours h "
    "JOIN volunteers v ON v.id = h.volunteer_id "
    "LEFT JOIN zones z ON z.id = h.zone_id "
)
_HOURS_FIELDS_TEXT = "id volunteer_code zone_code worked_on minutes activity notes"
_HOURS_FIELDS: tuple[str, ...] = tuple(_HOURS_FIELDS_TEXT.split())
MAX_DAILY_MINUTES = 16 * 60


get_volunteer = records.code_getter(
    "SELECT * FROM volunteers WHERE code = ?", _VOLUNTEER_FIELDS, "volunteer", "volunteer_not_found"
)


def _clean_date(value: str | None, field: str) -> str | None:
    if not value:
        return None
    parsed = timeutil.parse_date(value, field)
    if parsed > timeutil.today_utc():
        raise ValidationError(f"{field} must not be in the future", code="date_in_future")
    return timeutil.format_date(parsed)


def create_volunteer(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    email: str = "",
    phone: str = "",
    joined_on: str | None = None,
    orientation_on: str | None = None,
    waiver_on: str | None = None,
    emergency_contact: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "volunteer code")
    clean_name = validation.require_text(name, "name", max_length=120)
    clean_email = validation.require_email(email, "email")
    clean_phone = validation.optional_text(phone, "phone", max_length=40)
    clean_joined = _clean_date(joined_on, "joined_on")
    clean_orientation = _clean_date(orientation_on, "orientation_on")
    clean_waiver = _clean_date(waiver_on, "waiver_on")
    clean_contact = validation.optional_text(emergency_contact, "emergency_contact", max_length=160)
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        records.ensure_code_available(
            store.conn,
            "volunteers",
            clean_code,
            label="volunteer",
            error_code="duplicate_volunteer_code",
        )
        store.insert_register(
            actor,
            "volunteer",
            "INSERT INTO volunteers(code, name, email, phone, status, joined_on, "
            "orientation_on, waiver_on, emergency_contact, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'applicant', ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_email,
                clean_phone,
                clean_joined,
                clean_orientation,
                clean_waiver,
                clean_contact,
                clean_notes,
            ),
            clean_code,
        )
    return get_volunteer(store.conn, clean_code)


def update_onboarding(
    store: Store,
    actor: str,
    code: str,
    *,
    orientation_on: str | None = None,
    waiver_on: str | None = None,
    emergency_contact: str | None = None,
) -> dict[str, object]:
    clean_orientation = _clean_date(orientation_on, "orientation_on")
    clean_waiver = _clean_date(waiver_on, "waiver_on")
    clean_contact = (
        validation.optional_text(emergency_contact, "emergency_contact", max_length=160)
        if emergency_contact is not None
        else None
    )
    if clean_orientation is None and clean_waiver is None and clean_contact is None:
        raise ValidationError("nothing to update", code="no_changes")
    with store.write_transaction():
        volunteer = get_volunteer(store.conn, code)
        store.execute_audited(
            actor,
            "volunteer_onboarding",
            "volunteer",
            records.record_id(volunteer),
            "UPDATE volunteers SET orientation_on = COALESCE(?, orientation_on), "
            "waiver_on = COALESCE(?, waiver_on), "
            "emergency_contact = COALESCE(?, emergency_contact), updated_at = ? WHERE id = ?",
            (clean_orientation, clean_waiver, clean_contact, timeutil.now_stamp(), volunteer["id"]),
            {"code": volunteer["code"]},
        )
    return get_volunteer(store.conn, code)


def _volunteer_guard(_store: Store, volunteer: dict[str, object], status: str) -> None:
    if status == "active":
        missing = [
            field
            for field in ("orientation_on", "waiver_on", "emergency_contact")
            if not volunteer[field]
        ]
        if missing:
            raise ConflictError(
                f"volunteer {volunteer['code']} cannot go active; missing {', '.join(missing)}",
                code="volunteer_onboarding_incomplete",
            )


set_volunteer_status = records.status_setter(
    get_volunteer,
    vocab.VOLUNTEER_STATUSES,
    "volunteers",
    "volunteer",
    "volunteer",
    guard=_volunteer_guard,
)


list_volunteers = listing(
    "SELECT * FROM volunteers ",
    _VOLUNTEER_FIELDS,
    (("status", "status", vocab.VOLUNTEER_STATUSES),),
    search_columns=(),
    order_by="code",
)
