"""Event entry outcomes: withdrawal and check-in.

A withdrawal refunds the leaver in full and promotes the head of
the waitlist in the same transaction. Check-in issues the bib: an
entry races under the number it was checked in with. Entry
creation and listing stay in ``event_entries``.
"""

from __future__ import annotations

from ridgeward import event_register, event_updates, records, timeutil, validation
from ridgeward import ticketing_common as tc
from ridgeward import vocab_events as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.event_entries import _require_bib_free, get_entry
from ridgeward.store import Store


def _promote_head(store: Store, actor: str, event: dict[str, object]) -> dict[str, object] | None:
    """Promote the earliest waitlisted entry into a freed spot."""
    row = store.conn.execute(
        "SELECT id, code FROM event_entries WHERE event_id = ? "
        "AND status = 'waitlisted' ORDER BY id LIMIT 1",
        (event["id"],),
    ).fetchone()
    if row is None:
        return None
    store.execute_audited(
        actor,
        "promote",
        "event_entry",
        int(row["id"]),
        "UPDATE event_entries SET status = 'entered', updated_at = ? WHERE id = ?",
        (timeutil.now_stamp(), row["id"]),
        {"code": row["code"], "event": event["code"], "from": "waitlisted", "to": "entered"},
    )
    return get_entry(store.conn, str(row["code"]))


def withdraw_entry(
    store: Store,
    actor: str,
    code: str,
    *,
    on: str | None = None,
    reason: str | None = None,
) -> dict[str, object]:
    """Withdraw before the start: full refund, waitlist promoted."""
    withdrawn = timeutil.parse_date(on, "on") if on else timeutil.today_utc()
    clean_reason = validation.optional_text(reason, "reason", max_length=200) or "withdrawn"
    promoted: dict[str, object] | None = None
    with store.write_transaction():
        entry = get_entry(store.conn, code)
        if entry["status"] not in ("entered", "waitlisted", "checked_in"):
            raise ConflictError(
                f"entry {entry['code']} is {entry['status']} and cannot withdraw",
                code="entry_not_withdrawable",
            )
        event = event_register.get_event(store.conn, str(entry["event_code"]))
        event_register.require_status(
            event, ("open", "full"), "event_not_open", "withdrawal is closed"
        )
        if withdrawn < timeutil.parse_stored_date(str(entry["entered_on"])):
            raise ValidationError(
                f"withdrawal date {timeutil.format_date(withdrawn)} is before "
                f"the entry date {entry['entered_on']}",
                code="withdrawn_before_entry",
            )
        held_spot = entry["status"] in vocab.CONFIRMED_ENTRY_STATUSES
        refund = tc.num(entry, "fee_paid_cents") - tc.num(entry, "fee_refunded_cents")
        store.execute_audited(
            actor,
            "withdraw",
            "event_entry",
            records.record_id(entry),
            "UPDATE event_entries SET status = 'withdrawn', "
            "fee_refunded_cents = fee_paid_cents, withdrawn_on = ?, "
            "refund_reason = ?, updated_at = ? WHERE id = ?",
            (timeutil.format_date(withdrawn), clean_reason, timeutil.now_stamp(), entry["id"]),
            {"code": entry["code"], "event": event["code"], "refund_cents": refund},
        )
        if held_spot:
            promoted = _promote_head(store, actor, event)
        event_updates.sync_capacity_status(store, actor, event)
    result = get_entry(store.conn, code)
    result["refund_cents_this_withdrawal"] = refund
    result["promoted_entry"] = promoted["code"] if promoted else None
    return result


def check_in(
    store: Store,
    actor: str,
    code: str,
    *,
    bib_number: int | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Check an entered racer in, issuing (or confirming) their bib."""
    bib = validation.optional_int(bib_number, "bib_number", minimum=1, maximum=vocab.MAX_BIB_NUMBER)
    when = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    with store.write_transaction():
        entry = get_entry(store.conn, code)
        if entry["status"] == "waitlisted":
            raise ConflictError(
                f"entry {entry['code']} is waitlisted at position "
                f"{entry['waitlist_position']} and holds no spot to check in",
                code="entry_waitlisted",
            )
        records.require_status(entry, "entered", "entry", "entry_not_entered")
        event = event_register.get_event(store.conn, str(entry["event_code"]))
        event_register.require_status(
            event, ("open", "full"), "event_not_open", "check-in is closed"
        )
        if when > timeutil.parse_stored_datetime(str(event["ends_at"])):
            raise ValidationError(
                f"check-in at {timeutil.format_datetime(when)} is after the "
                f"event ends {event['ends_at']}",
                code="checkin_after_end",
            )
        issued = entry["bib_number"]
        if bib is not None and issued is not None and bib != int(str(issued)):
            raise ConflictError(
                f"entry {entry['code']} already holds bib {issued}, not {bib}",
                code="bib_mismatch",
            )
        final_bib = bib if issued is None else int(str(issued))
        if final_bib is None:
            raise ValidationError(
                f"entry {entry['code']} has no bib yet; pass --bib to issue one",
                code="bib_required",
            )
        _require_bib_free(
            store.conn, records.record_id(event), final_bib, except_pk=records.record_id(entry)
        )
        store.execute_audited(
            actor,
            "check_in",
            "event_entry",
            records.record_id(entry),
            "UPDATE event_entries SET status = 'checked_in', bib_number = ?, "
            "checked_in_at = ?, updated_at = ? WHERE id = ?",
            (final_bib, timeutil.format_datetime(when), timeutil.now_stamp(), entry["id"]),
            {"code": entry["code"], "event": event["code"], "bib_number": final_bib},
        )
    return get_entry(store.conn, code)
