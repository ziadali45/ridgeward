"""The event register: events, their course, and their officials.

An event is drafted with its kind, zone, start and end, exact-cent
entry fee, and capacity. It opens only once a course is set and a
course setter and a safety lead (different members) are assigned.
``full`` is earned by capacity and handed back when a spot frees.
Starting refunds the waitlist, who can no longer be promoted;
completing requires every confirmed entry resulted and no open
protest; cancelling refunds every live entry exactly what it paid
less what it was already refunded, in one transaction.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import records, timeutil, validation, zones
from ridgeward import ticketing_common as tc
from ridgeward import vocab_events as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_EVENT_SELECT = (
    "SELECT e.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM event_entries en WHERE en.event_id = e.id "
    "AND en.status IN ('entered', 'checked_in')) AS confirmed_entries, "
    "(SELECT COUNT(*) FROM event_entries en WHERE en.event_id = e.id "
    "AND en.status = 'waitlisted') AS waitlisted_entries, "
    "(SELECT COUNT(*) FROM event_entries en WHERE en.event_id = e.id "
    "AND en.status = 'checked_in') AS checked_in_entries, "
    "(SELECT COUNT(*) FROM event_results r WHERE r.event_id = e.id) "
    "AS resulted_entries, "
    "(SELECT COUNT(*) FROM event_protests pr WHERE pr.event_id = e.id "
    "AND pr.status = 'filed') AS open_protests, "
    "(SELECT COUNT(*) FROM event_officials o WHERE o.event_id = e.id) "
    "AS officials_count, "
    "(SELECT COUNT(DISTINCT o.member_id) FROM event_officials o "
    "WHERE o.event_id = e.id AND o.role IN ('course_setter', 'safety_lead')) "
    "AS required_official_members, "
    "(SELECT COALESCE(SUM(en.fee_paid_cents), 0) FROM event_entries en "
    "WHERE en.event_id = e.id) AS gross_cents, "
    "(SELECT COALESCE(SUM(en.fee_refunded_cents), 0) FROM event_entries en "
    "WHERE en.event_id = e.id) AS refunded_cents "
    "FROM events e JOIN zones z ON z.id = e.zone_id "
)
_EVENT_FIELDS_TEXT = (
    "id code name kind zone_code starts_at ends_at entry_fee_cents capacity status "
    "course_name course_length_m course_vertical_m protest_window_minutes "
    "confirmed_entries waitlisted_entries checked_in_entries resulted_entries "
    "open_protests officials_count gross_cents refunded_cents notes"
)
_EVENT_FIELDS: tuple[str, ...] = tuple(_EVENT_FIELDS_TEXT.split())


def _event_dict(row: records.Row) -> dict[str, object]:
    event = records.row_dict(row, _EVENT_FIELDS)
    confirmed = tc.num(event, "confirmed_entries")
    event["spots_remaining"] = max(0, tc.num(event, "capacity") - confirmed)
    event["net_cents"] = tc.num(event, "gross_cents") - tc.num(event, "refunded_cents")
    event["course_set"] = bool(event["course_name"]) and event["course_length_m"] is not None
    event["required_officials_met"] = int(row["required_official_members"]) >= 2
    return event


def notes_and_stamps(notes: str) -> tuple[str, str, str]:
    """The notes/created/updated tail every event insert ends with."""
    stamp = timeutil.now_stamp()
    return validation.optional_text(notes, "notes"), stamp, stamp


def require_status(
    event: dict[str, object], allowed: tuple[str, ...], code: str, detail: str
) -> None:
    """Refuse an action the event's current status does not allow."""
    if event["status"] not in allowed:
        raise ConflictError(f"event {event['code']} is {event['status']}; {detail}", code=code)


def get_event(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _EVENT_SELECT + "WHERE e.code = ?", code, "event", "event_not_found"
    )
    return _event_dict(row)


def _course_shape(
    course_name: str | None, length_m: int | None, vertical_m: int | None
) -> tuple[str, int | None, int | None]:
    """A course is a name and a length together, or neither yet."""
    name = validation.optional_text(course_name, "course_name", max_length=160)
    length = validation.optional_int(
        length_m, "course_length_m", minimum=1, maximum=vocab.MAX_COURSE_LENGTH_M
    )
    vertical = validation.optional_int(
        vertical_m, "course_vertical_m", minimum=0, maximum=vocab.MAX_COURSE_VERTICAL_M
    )
    if bool(name) != (length is not None):
        raise ValidationError(
            "course_name and course_length_m are set together", code="course_incomplete"
        )
    if vertical is not None and length is None:
        raise ValidationError(
            "course_vertical_m needs a course length first", code="course_incomplete"
        )
    return name, length, vertical


def create_event(
    store: Store,
    actor: str,
    code: str,
    *,
    kind: str,
    name: str,
    zone_code: str,
    starts_at: str,
    ends_at: str,
    entry_fee_cents: int,
    capacity: int,
    course_name: str | None = None,
    course_length_m: int | None = None,
    course_vertical_m: int | None = None,
    protest_window_minutes: int = vocab.DEFAULT_PROTEST_WINDOW_MINUTES,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "event code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_kind = validation.require_choice(kind, "kind", vocab.EVENT_KINDS)
    starts, ends = timeutil.event_window(
        starts_at,
        ends_at,
        message=f"ends_at {ends_at} must be after starts_at {starts_at}",
        code="event_ends_before_start",
    )
    if ends - starts > timedelta(days=vocab.MAX_EVENT_DAYS):
        raise ValidationError(
            f"an event runs at most {vocab.MAX_EVENT_DAYS} days", code="event_too_long"
        )
    fee = validation.require_int(
        entry_fee_cents, "entry_fee_cents", minimum=0, maximum=vocab.MAX_ENTRY_FEE_CENTS
    )
    seats = validation.require_int(capacity, "capacity", minimum=1, maximum=vocab.MAX_CAPACITY)
    window = validation.require_int(
        protest_window_minutes,
        "protest_window_minutes",
        minimum=0,
        maximum=vocab.MAX_PROTEST_WINDOW_MINUTES,
    )
    course, length, vertical = _course_shape(course_name, course_length_m, course_vertical_m)
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code)
        records.ensure_code_available(
            store.conn, "events", clean_code, "event", "duplicate_event_code"
        )
        store.insert_audited(
            actor,
            "create",
            "event",
            "INSERT INTO events(code, name, kind, zone_id, starts_at, ends_at, "
            "entry_fee_cents, capacity, status, course_name, course_length_m, "
            "course_vertical_m, protest_window_minutes, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                zone_pk,
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends),
                fee,
                seats,
                course,
                length,
                vertical,
                window,
                *notes_and_stamps(notes),
            ),
            {"code": clean_code, "kind": clean_kind, "capacity": seats},
        )
    return get_event(store.conn, clean_code)


list_events = listing(
    _EVENT_SELECT,
    _EVENT_FIELDS,
    (
        ("status", "e.status", vocab.EVENT_STATUSES),
        ("kind", "e.kind", vocab.EVENT_KINDS),
        ("zone_code", "e.zone_id", lambda conn, v: zones.zone_id(conn, str(v)) if v else None),
    ),
    order_by="e.starts_at",
    mapper=_event_dict,
)


def _audit_status(
    store: Store, actor: str, event: dict[str, object], to: str, **extra: object
) -> None:
    store.audit(
        actor,
        "status",
        "event",
        records.record_id(event),
        {"code": event["code"], "from": event["status"], "to": to, **extra},
    )


def sync_capacity_status(store: Store, actor: str, event: dict[str, object]) -> str:
    """Earn or hand back ``full`` from the confirmed-entry count.

    Runs inside the caller's transaction after any change to who
    holds a spot, so the status and the entries move together.
    """
    status = str(event["status"])
    if status not in ("open", "full"):
        return status
    fresh = get_event(store.conn, str(event["code"]))
    confirmed = tc.num(fresh, "confirmed_entries")
    capacity = tc.num(fresh, "capacity")
    earned = "full" if confirmed >= capacity else "open"
    if earned != status:
        store.conn.execute(
            "UPDATE events SET status = ?, updated_at = ? WHERE id = ?",
            (earned, timeutil.now_stamp(), event["id"]),
        )
        _audit_status(store, actor, event, earned, earned="capacity")
    return earned


def update_event(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    entry_fee_cents: int | None = None,
    capacity: int | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct an event; the fee locks once entries can be sold."""
    updates = validation.collect_updates(
        ("name", name, validation.text("name")),
        (
            "entry_fee_cents",
            entry_fee_cents,
            validation.bounded("entry_fee_cents", vocab.MAX_ENTRY_FEE_CENTS),
        ),
        ("capacity", capacity, validation.bounded("capacity", vocab.MAX_CAPACITY, 1)),
        ("notes", notes, validation.optional("notes")),
    )
    with store.write_transaction():
        event = get_event(store.conn, code)
        status = str(event["status"])
        if status in ("completed", "cancelled"):
            raise ConflictError(
                f"event {event['code']} is {status} and cannot be corrected",
                code="event_terminal",
            )
        if "entry_fee_cents" in updates and status != "draft":
            raise ConflictError(
                "the entry fee locks once the event leaves draft; "
                "entries already sold keep their price",
                code="fee_locked",
            )
        if "capacity" in updates:
            if status == "running":
                raise ConflictError(
                    "capacity cannot change while the event is running",
                    code="capacity_locked",
                )
            confirmed = tc.num(event, "confirmed_entries")
            if int(str(updates["capacity"])) < confirmed:
                raise ConflictError(
                    f"capacity {updates['capacity']} is below the {confirmed} "
                    "confirmed entries already holding spots",
                    code="capacity_below_entries",
                )
        records.apply_updates(
            store, actor, table="events", entity="event", record=event, updates=updates
        )
        sync_capacity_status(store, actor, get_event(store.conn, code))
    return get_event(store.conn, code)
