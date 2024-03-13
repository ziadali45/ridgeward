"""Event lifecycle: setting the course and moving an event's status.

event_register drafts and updates the event itself; this module
owns the earned moves -- opening only with course and officials
in place, starting with waitlist refunds, completing only when
every entry is resulted and no protest stands, and cancelling
with exact refunds -- in one transaction each."""

from __future__ import annotations

from ridgeward import records, timeutil, validation
from ridgeward import ticketing_common as tc
from ridgeward import vocab_events as vocab
from ridgeward.errors import ConflictError
from ridgeward.event_register import (
    _course_shape,
    get_event,
)
from ridgeward.event_updates import _audit_status
from ridgeward.store import Store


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
                f"the course locks once event {event['code']} opens (now {event['status']})",
                code="course_locked",
            )
        records.apply_updates(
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
        store.execute_audited(
            actor,
            "refund",
            "event_entry",
            int(row["id"]),
            "UPDATE event_entries SET status = 'refunded', "
            "fee_refunded_cents = fee_paid_cents, refund_reason = ?, "
            "updated_at = ? WHERE id = ?",
            (reason, timeutil.now_stamp(), row["id"]),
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


def _require_completable(conn: records.Connection, event: dict[str, object]) -> None:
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
        records.require_transition(vocab.EVENT_TRANSITIONS, event, clean_status, "event")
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
        _audit_status(store, actor, event, clean_status)
    moved = get_event(store.conn, code)
    moved["previous_status"] = event["status"]
    moved["refunded_count"] = refunded_count
    moved["refunded_cents_this_move"] = refunded_cents
    return moved
