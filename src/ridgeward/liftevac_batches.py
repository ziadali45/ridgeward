"""Lift evacuation chair batches: per-chair evacuee accounting.

Split from ``liftevac``, which keeps starting and advancing
evacuation events. An evacuation is complete only when every
chair on the line has been accounted for, occupied or empty;
each chair is recorded once, in batches as crews work the
line, and the event counters move in the same transaction
as the batch that caused them, so progress can never drift
from the chair log.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, DuplicateError, ValidationError
from ridgeward.liftevac_queries import get_event
from ridgeward.store import Store


def record_batch(
    store: Store,
    actor: str,
    *,
    event_code: str,
    chair_number: int,
    evacuees: int,
    lowered_at: str | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_chair = validation.require_int(chair_number, "chair_number", minimum=1, maximum=1000)
    clean_evacuees = validation.require_int(evacuees, "evacuees", minimum=0, maximum=12)
    when = timeutil.parse_datetime(lowered_at, "lowered_at") if lowered_at else timeutil.now_utc()
    clean_note = validation.optional_text(note, "note", max_length=500)
    with store.write_transaction():
        event = get_event(store.conn, event_code)
        if event["status"] != "in_progress":
            raise ConflictError(
                f"evacuation {event['code']} is {event['status']} and takes no batches",
                code="evacuation_closed",
            )
        if clean_chair > int(str(event["chair_count"])):
            raise ValidationError(
                f"chair_number {clean_chair} exceeds the {event['chair_count']} chairs "
                f"on plan {event['plan_code']}",
                code="out_of_range",
            )
        if clean_evacuees > int(str(event["seats_per_chair"])):
            raise ValidationError(
                f"evacuees {clean_evacuees} exceeds {event['seats_per_chair']} seats per chair",
                code="out_of_range",
            )
        if when < timeutil.parse_stored_datetime(str(event["started_at"])):
            raise ValidationError(
                "lowered_at must not precede the evacuation start", code="date_before_report"
            )
        duplicate = store.conn.execute(
            "SELECT id FROM evacuation_batches WHERE event_id = ? AND chair_number = ?",
            (records.record_id(event), clean_chair),
        ).fetchone()
        if duplicate is not None:
            raise DuplicateError(
                f"chair {clean_chair} is already accounted for in evacuation {event['code']}",
                code="duplicate_chair",
            )
        new_id = store.insert_and_update(
            actor,
            "batch",
            "evacuation_event",
            records.record_id(event),
            "INSERT INTO evacuation_batches(event_id, chair_number, evacuees, lowered_at, "
            "recorded_by, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(event),
                clean_chair,
                clean_evacuees,
                timeutil.format_datetime(when),
                actor,
                clean_note,
                timeutil.now_stamp(),
            ),
            "UPDATE evacuation_events SET chairs_cleared = chairs_cleared + 1, "
            "evacuees_lowered = evacuees_lowered + ?, updated_at = ? WHERE id = ?",
            (clean_evacuees, timeutil.now_stamp(), records.record_id(event)),
            {"code": event["code"], "chair": clean_chair, "evacuees": clean_evacuees},
        )
    row = store.conn.execute(
        "SELECT b.*, e.code AS event_code FROM evacuation_batches b "
        "JOIN evacuation_events e ON e.id = b.event_id WHERE b.id = ?",
        (new_id,),
    ).fetchone()
    batch = records.row_dict(
        row, ("id", "event_code", "chair_number", "evacuees", "lowered_at", "recorded_by", "note")
    )
    batch["event"] = get_event(store.conn, event_code)
    return batch
