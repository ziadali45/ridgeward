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

import sqlite3
from datetime import timedelta

from ridgeward import members, records, terrain_common, timeutil, validation, zones
from ridgeward import ticketing_common as tc
from ridgeward import vocab_events as vocab
from ridgeward.errors import ConflictError, DuplicateError, NotFoundError, ValidationError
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
_OFFICIAL_SELECT = (
    "SELECT o.*, e.code AS event_code, m.code AS member_code, "
    "m.name AS member_name FROM event_officials o "
    "JOIN events e ON e.id = o.event_id JOIN members m ON m.id = o.member_id "
)
_OFFICIAL_FIELDS_TEXT = "id event_code member_code member_name role notes"
_OFFICIAL_FIELDS: tuple[str, ...] = tuple(_OFFICIAL_FIELDS_TEXT.split())


def _event_dict(row: sqlite3.Row) -> dict[str, object]:
    event = records.row_dict(row, _EVENT_FIELDS)
    confirmed = tc.num(event, "confirmed_entries")
    event["spots_remaining"] = max(0, tc.num(event, "capacity") - confirmed)
    event["net_cents"] = tc.num(event, "gross_cents") - tc.num(event, "refunded_cents")
    event["course_set"] = bool(event["course_name"]) and event["course_length_m"] is not None
    event["required_officials_met"] = int(row["required_official_members"]) >= 2
    return event


def get_event(conn: sqlite3.Connection, code: str) -> dict[str, object]:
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
    name: str,
    kind: str,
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
    starts = timeutil.parse_datetime(starts_at, "starts_at")
    ends = timeutil.parse_datetime(ends_at, "ends_at")
    if ends <= starts:
        raise ValidationError(
            f"ends_at {ends_at} must be after starts_at {starts_at}",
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
                validation.optional_text(notes, "notes"),
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"code": clean_code, "kind": clean_kind, "capacity": seats},
        )
    return get_event(store.conn, clean_code)


def list_events(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    zone_code: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.EVENT_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.EVENT_KINDS)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    return records.filtered_rows(
        conn,
        _EVENT_SELECT,
        _EVENT_FIELDS,
        (("e.status", clean_status), ("e.kind", clean_kind), ("e.zone_id", zone_pk)),
        search_pattern=validation.search_pattern(search),
        search_columns=("e.code", "e.name"),
        order_by="e.starts_at",
        mapper=_event_dict,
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
        store.audit(
            actor,
            "status",
            "event",
            records.record_id(event),
            {"code": event["code"], "from": status, "to": earned, "earned": "capacity"},
        )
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
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = validation.require_text(name, "name", max_length=160)
    if entry_fee_cents is not None:
        updates["entry_fee_cents"] = validation.require_int(
            entry_fee_cents, "entry_fee_cents", minimum=0, maximum=vocab.MAX_ENTRY_FEE_CENTS
        )
    if capacity is not None:
        updates["capacity"] = validation.require_int(
            capacity, "capacity", minimum=1, maximum=vocab.MAX_CAPACITY
        )
    if notes is not None:
        updates["notes"] = validation.optional_text(notes, "notes")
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
        terrain_common.apply_updates(
            store, actor, table="events", entity="event", record=event, updates=updates
        )
        sync_capacity_status(store, actor, get_event(store.conn, code))
    return get_event(store.conn, code)


def set_course(
    store: Store,
    actor: str,
    code: str,
    *,
    course_name: str,
    course_length_m: int,
    course_vertical_m: int | None = None,
) -> dict[str, object]:
    """Set or replace the course while drafting; it locks at open."""
    course, length, vertical = _course_shape(course_name, course_length_m, course_vertical_m)
    with store.write_transaction():
        event = get_event(store.conn, code)
        if event["status"] != "draft":
            raise ConflictError(
                f"the course locks once event {event['code']} opens "
                f"(now {event['status']})",
                code="course_locked",
            )
        terrain_common.apply_updates(
            store,
            actor,
            table="events",
            entity="event",
            record=event,
            updates={
                "course_name": course,
                "course_length_m": length,
                "course_vertical_m": vertical,
            },
        )
    return get_event(store.conn, code)


def list_officials(
    conn: sqlite3.Connection, *, event_code: str | None = None, role: str | None = None
) -> list[dict[str, object]]:
    clean_role = validation.optional_choice(role, "role", vocab.OFFICIAL_ROLES)
    event_pk = records.record_id(get_event(conn, event_code)) if event_code else None
    rows = conn.execute(
        _OFFICIAL_SELECT
        + "WHERE (? IS NULL OR o.event_id = ?) AND (? IS NULL OR o.role = ?) "
        "ORDER BY e.starts_at, o.role, m.code",
        (event_pk, event_pk, clean_role, clean_role),
    ).fetchall()
    return [records.row_dict(row, _OFFICIAL_FIELDS) for row in rows]


def _official_row(
    conn: sqlite3.Connection, event_pk: int, member_pk: int, role: str
) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        _OFFICIAL_SELECT + "WHERE o.event_id = ? AND o.member_id = ? AND o.role = ?",
        (event_pk, member_pk, role),
    ).fetchone()
    return row


def assign_official(
    store: Store,
    actor: str,
    *,
    event_code: str,
    member_code: str,
    role: str,
    notes: str = "",
) -> dict[str, object]:
    clean_role = validation.require_choice(role, "role", vocab.OFFICIAL_ROLES)
    with store.write_transaction():
        event = get_event(store.conn, event_code)
        if event["status"] not in ("draft", "open", "full"):
            raise ConflictError(
                f"officials cannot change while event {event['code']} is {event['status']}",
                code="officials_locked",
            )
        member = members.active_member(store.conn, member_code, "official")
        event_pk = records.record_id(event)
        member_pk = records.record_id(member)
        if _official_row(store.conn, event_pk, member_pk, clean_role) is not None:
            raise DuplicateError(
                f"{member['code']} is already {clean_role} for {event['code']}",
                code="duplicate_official",
            )
        if clean_role in vocab.REQUIRED_OFFICIAL_ROLES:
            other = next(r for r in vocab.REQUIRED_OFFICIAL_ROLES if r != clean_role)
            if _official_row(store.conn, event_pk, member_pk, other) is not None:
                raise ConflictError(
                    f"{member['code']} is already {other}; the course setter and "
                    "the safety lead must be different members",
                    code="official_role_conflict",
                )
        new_id = store.insert_audited(
            actor,
            "assign",
            "event_official",
            "INSERT INTO event_officials(event_id, member_id, role, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                event_pk,
                member_pk,
                clean_role,
                validation.optional_text(notes, "notes"),
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"event": event["code"], "member": member["code"], "role": clean_role},
        )
        row = store.conn.execute(_OFFICIAL_SELECT + "WHERE o.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _OFFICIAL_FIELDS)


def remove_official(
    store: Store, actor: str, *, event_code: str, member_code: str, role: str
) -> dict[str, object]:
    clean_role = validation.require_choice(role, "role", vocab.OFFICIAL_ROLES)
    with store.write_transaction():
        event = get_event(store.conn, event_code)
        if event["status"] not in ("draft", "open", "full"):
            raise ConflictError(
                f"officials cannot change while event {event['code']} is {event['status']}",
                code="officials_locked",
            )
        member = members.get_member(store.conn, member_code)
        row = _official_row(
            store.conn, records.record_id(event), records.record_id(member), clean_role
        )
        if row is None:
            raise NotFoundError(
                f"{member['code']} is not {clean_role} for {event['code']}",
                code="official_not_found",
            )
        if clean_role in vocab.REQUIRED_OFFICIAL_ROLES and event["status"] != "draft":
            holders = store.conn.execute(
                "SELECT COUNT(*) AS n FROM event_officials WHERE event_id = ? AND role = ?",
                (event["id"], clean_role),
            ).fetchone()
            if int(holders["n"]) <= 1:
                raise ConflictError(
                    f"{event['code']} is {event['status']}; its last {clean_role} "
                    "cannot be removed",
                    code="required_official_locked",
                )
        removed = records.row_dict(row, _OFFICIAL_FIELDS)
        store.conn.execute("DELETE FROM event_officials WHERE id = ?", (removed["id"],))
        store.audit(
            actor,
            "remove",
            "event_official",
            records.record_id(removed),
            {"event": event["code"], "member": member["code"], "role": clean_role},
        )
    removed["removed"] = True
    return removed


def _refund_entries(
    store: Store, actor: str, event: dict[str, object], statuses: tuple[str, ...], reason: str
) -> tuple[int, int]:
    """Refund live entries in ``statuses`` exactly; returns count, cents."""
    marks = ", ".join("?" for _ in statuses)
    rows = store.conn.execute(
        "SELECT id, code, fee_paid_cents, fee_refunded_cents FROM event_entries "
        f"WHERE event_id = ? AND status IN ({marks}) ORDER BY id",
        (event["id"], *statuses),
    ).fetchall()
    refunded_cents = 0
    for row in rows:
        owed = int(row["fee_paid_cents"]) - int(row["fee_refunded_cents"])
        store.conn.execute(
            "UPDATE event_entries SET status = 'refunded', "
            "fee_refunded_cents = fee_paid_cents, refund_reason = ?, "
            "updated_at = ? WHERE id = ?",
            (reason, timeutil.now_stamp(), row["id"]),
        )
        store.audit(
            actor,
            "refund",
            "event_entry",
            int(row["id"]),
            {"code": row["code"], "event": event["code"], "refund_cents": owed, "reason": reason},
        )
        refunded_cents += owed
    return len(rows), refunded_cents


def _require_openable(event: dict[str, object]) -> None:
    if not event["course_set"]:
        raise ConflictError(
            f"event {event['code']} has no course set; set one before opening",
            code="course_not_set",
        )
    if not event["required_officials_met"]:
        raise ConflictError(
            f"event {event['code']} needs a course setter and a safety lead "
            "(different members) before opening",
            code="officials_missing",
        )


def _require_completable(conn: sqlite3.Connection, event: dict[str, object]) -> None:
    unresulted = conn.execute(
        "SELECT COUNT(*) AS n FROM event_entries en WHERE en.event_id = ? "
        "AND en.status IN ('entered', 'checked_in') AND NOT EXISTS "
        "(SELECT 1 FROM event_results r WHERE r.entry_id = en.id)",
        (event["id"],),
    ).fetchone()
    if int(unresulted["n"]):
        raise ConflictError(
            f"{unresulted['n']} confirmed entries of {event['code']} have no "
            "result yet; record one (DNS counts) before completing",
            code="entries_unresulted",
        )
    if tc.num(event, "open_protests"):
        raise ConflictError(
            f"event {event['code']} has {event['open_protests']} open protests; "
            "decide them before completing",
            code="open_protests",
        )


def set_event_status(
    store: Store, actor: str, code: str, status: str, *, reason: str | None = None
) -> dict[str, object]:
    """Move an event; ``full`` is earned, never asked for here."""
    clean_status = validation.require_choice(status, "status", vocab.EVENT_MANUAL_STATUSES)
    clean_reason = validation.optional_text(reason, "reason", max_length=200)
    refunded_count = 0
    refunded_cents = 0
    with store.write_transaction():
        event = get_event(store.conn, code)
        records.require_transition(
            vocab.EVENT_TRANSITIONS, str(event["status"]), clean_status, "event", str(event["code"])
        )
        if clean_status == "open":
            _require_openable(event)
        elif clean_status == "running":
            if not tc.num(event, "confirmed_entries"):
                raise ConflictError(
                    f"event {event['code']} has no confirmed entries to start",
                    code="no_entries",
                )
            refunded_count, refunded_cents = _refund_entries(
                store, actor, event, ("waitlisted",), "waitlist_not_promoted"
            )
        elif clean_status == "completed":
            _require_completable(store.conn, event)
        elif clean_status == "cancelled":
            refunded_count, refunded_cents = _refund_entries(
                store,
                actor,
                event,
                ("entered", "waitlisted", "checked_in"),
                clean_reason or "event_cancelled",
            )
        store.conn.execute(
            "UPDATE events SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), event["id"]),
        )
        store.audit(
            actor,
            "status",
            "event",
            records.record_id(event),
            {"code": event["code"], "from": event["status"], "to": clean_status},
        )
    moved = get_event(store.conn, code)
    moved["previous_status"] = event["status"]
    moved["refunded_count"] = refunded_count
    moved["refunded_cents_this_move"] = refunded_cents
    return moved
