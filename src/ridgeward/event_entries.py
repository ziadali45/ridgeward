"""Event entries: who races, in which category, with which bib.

An entry snapshots the event fee and must pay it exactly; there is
no discount to reconcile later. Category comes from age on the
start date and sex, never from the entrant's say-so. Confirmed
entries hold capacity spots; once the event is full a new entry
waitlists (or is refused outright when the caller will not wait),
and a withdrawal refunds the leaver in full and promotes the head
of the waitlist in the same transaction. Check-in issues the bib:
an entry races under the number it was checked in with.
"""

from __future__ import annotations

from ridgeward import event_register, records, timeutil, validation
from ridgeward import ticketing_common as tc
from ridgeward import vocab_events as vocab
from ridgeward.errors import ConflictError, DuplicateError, ValidationError
from ridgeward.store import Store

_ENTRY_SELECT = (
    "SELECT en.*, e.code AS event_code, e.kind AS event_kind, "
    "e.status AS event_status, e.starts_at AS event_starts_at "
    "FROM event_entries en JOIN events e ON e.id = en.event_id "
)
_ENTRY_FIELDS_TEXT = (
    "id code event_code event_kind event_status entrant_name birth_date sex "
    "age_at_start category bib_number status fee_due_cents fee_paid_cents "
    "fee_refunded_cents entered_on checked_in_at withdrawn_on refund_reason notes"
)
_ENTRY_FIELDS: tuple[str, ...] = tuple(_ENTRY_FIELDS_TEXT.split())


def _entry_dict(conn: records.Connection, row: records.Row) -> dict[str, object]:
    entry = records.row_dict(row, _ENTRY_FIELDS)
    entry["net_cents"] = tc.num(entry, "fee_paid_cents") - tc.num(entry, "fee_refunded_cents")
    entry["waitlist_position"] = None
    if entry["status"] == "waitlisted":
        ahead = conn.execute(
            "SELECT COUNT(*) AS n FROM event_entries WHERE event_id = ? "
            "AND status = 'waitlisted' AND id < ?",
            (row["event_id"], row["id"]),
        ).fetchone()
        entry["waitlist_position"] = int(ahead["n"]) + 1
    return entry


def get_entry(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _ENTRY_SELECT + "WHERE en.code = ?", code, "event entry", "entry_not_found"
    )
    return _entry_dict(conn, row)


def _bib_taken(conn: records.Connection, event_pk: int, bib: int, except_pk: int = 0) -> bool:
    row = conn.execute(
        "SELECT id FROM event_entries WHERE event_id = ? AND bib_number = ? "
        "AND status NOT IN ('withdrawn', 'refunded') AND id != ?",
        (event_pk, bib, except_pk),
    ).fetchone()
    return row is not None


def _require_bib_free(
    conn: records.Connection, event_pk: int, bib: int, except_pk: int = 0
) -> None:
    if _bib_taken(conn, event_pk, bib, except_pk):
        raise DuplicateError(f"bib {bib} is already issued in this event", code="duplicate_bib")


def add_entry(
    store: Store,
    actor: str,
    code: str,
    *,
    event_code: str,
    entrant_name: str,
    birth_date: str,
    sex: str,
    bib_number: int | None = None,
    fee_paid_cents: int | None = None,
    entered_on: str | None = None,
    no_waitlist: bool = False,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "entry code")
    entrant = validation.require_text(entrant_name, "entrant_name", max_length=160)
    clean_sex = validation.require_choice(sex, "sex", vocab.SEXES)
    born = timeutil.parse_date(birth_date, "birth_date")
    bib = validation.optional_int(bib_number, "bib_number", minimum=1, maximum=vocab.MAX_BIB_NUMBER)
    entered = timeutil.parse_date(entered_on, "entered_on") if entered_on else timeutil.today_utc()
    with store.write_transaction():
        event = event_register.get_event(store.conn, event_code)
        event_register.require_status(
            event, ("open", "full"), "event_not_open", "entries need an open event"
        )
        start_day = timeutil.parse_stored_datetime(str(event["starts_at"])).date()
        if entered > start_day:
            raise ValidationError(
                f"entered_on {timeutil.format_date(entered)} is after the event "
                f"starts {timeutil.format_date(start_day)}",
                code="entered_after_start",
            )
        age = tc.age_on(born, start_day)
        minimum = vocab.KIND_MIN_AGE[str(event["kind"])]
        if age < minimum or age > vocab.MAX_ENTRANT_AGE:
            raise ValidationError(
                f"entrant age {age} at the start is outside {minimum}-"
                f"{vocab.MAX_ENTRANT_AGE} for a {event['kind']} event",
                code="age_outside_kind",
            )
        due = tc.num(event, "entry_fee_cents")
        paid = due if fee_paid_cents is None else fee_paid_cents
        paid = validation.require_int(paid, "fee_paid_cents", minimum=0)
        if paid != due:
            raise ValidationError(
                f"fee_paid_cents {paid} must equal the entry fee {due} exactly",
                code="fee_mismatch",
            )
        event_pk = records.record_id(event)
        records.ensure_code_available(
            store.conn, "event_entries", clean_code, "event entry", "duplicate_entry_code"
        )
        same_person = store.conn.execute(
            "SELECT code FROM event_entries WHERE event_id = ? AND entrant_name = ? "
            "AND birth_date = ? AND status NOT IN ('withdrawn', 'refunded')",
            (event_pk, entrant, timeutil.format_date(born)),
        ).fetchone()
        if same_person is not None:
            raise DuplicateError(
                f"{entrant} is already entered as {same_person['code']}",
                code="duplicate_entrant",
            )
        if bib is not None:
            _require_bib_free(store.conn, event_pk, bib)
        confirmed = tc.num(event, "confirmed_entries")
        if confirmed >= tc.num(event, "capacity"):
            if no_waitlist:
                raise ConflictError(
                    f"event {event['code']} is full at {event['capacity']} entries",
                    code="capacity_full",
                )
            status = "waitlisted"
        else:
            status = "entered"
        store.insert_audited(
            actor,
            "create",
            "event_entry",
            "INSERT INTO event_entries(code, event_id, entrant_name, birth_date, sex, "
            "age_at_start, category, bib_number, status, fee_due_cents, fee_paid_cents, "
            "entered_on, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                event_pk,
                entrant,
                timeutil.format_date(born),
                clean_sex,
                age,
                vocab.category_for(age, clean_sex),
                bib,
                status,
                due,
                paid,
                timeutil.format_date(entered),
                *event_register.notes_and_stamps(notes),
            ),
            {"code": clean_code, "event": event["code"], "status": status, "paid_cents": paid},
        )
        event_register.sync_capacity_status(store, actor, event)
    return get_entry(store.conn, clean_code)


def list_entries(
    conn: records.Connection,
    *,
    event_code: str | None = None,
    status: str | None = None,
    category: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.ENTRY_STATUSES)
    clean_category = validation.optional_text(category, "category", max_length=40) or None
    event_pk = records.record_id(event_register.get_event(conn, event_code)) if event_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _ENTRY_SELECT + "WHERE (? IS NULL OR en.event_id = ?) AND (? IS NULL OR en.status = ?) "
        "AND (? IS NULL OR en.category = ?) "
        "AND (? IS NULL OR en.code LIKE ? ESCAPE '\\' "
        "OR en.entrant_name LIKE ? ESCAPE '\\') "
        "ORDER BY e.starts_at, en.id",
        (
            event_pk,
            event_pk,
            clean_status,
            clean_status,
            clean_category,
            clean_category,
            pattern,
            pattern,
            pattern,
        ),
    ).fetchall()
    return [_entry_dict(conn, row) for row in rows]
