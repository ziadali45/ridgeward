"""Boundary segment corrections and manual status changes.

Status is earned, not declared: the manual command only closes
a segment or reopens a closed one into needs_repair, and a
shorter check interval pulls the next due date in with it.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import records, terrain_boundary, timeutil, validation, vocab_terrain
from ridgeward.store import Store


def update_segment(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    length_m: int | None = None,
    check_interval_days: int | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct segment facts; a shorter interval pulls the due date in."""
    updates = validation.collect_updates(
        ("name", name, validation.text("name")),
        (
            "length_m",
            length_m,
            validation.bounded("length_m", vocab_terrain.MAX_SEGMENT_LENGTH_M, 1),
        ),
        (
            "check_interval_days",
            check_interval_days,
            validation.bounded("check_interval_days", vocab_terrain.MAX_CHECK_INTERVAL_DAYS, 1),
        ),
        ("notes", notes, validation.optional("notes")),
    )
    with store.write_transaction():
        segment = terrain_boundary.get_segment(store.conn, code)
        if "check_interval_days" in updates and segment["last_checked_on"]:
            base = timeutil.parse_stored_date(str(segment["last_checked_on"]))
            due = base + timedelta(days=int(str(updates["check_interval_days"])))
            updates["next_due_on"] = timeutil.format_date(due)
        records.apply_updates(
            store, actor, "boundary_segments", "boundary_segment", segment, updates
        )
    return terrain_boundary.get_segment(store.conn, code)


def set_segment_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_terrain.SEGMENT_STATUSES)
    with store.write_transaction():
        segment = terrain_boundary.get_segment(store.conn, code)
        records.require_transition(
            vocab_terrain.SEGMENT_TRANSITIONS, segment, clean_status, "segment"
        )
        # Reopening a closed segment makes its check due immediately:
        # nobody has verified the line while it was out of service.
        due = (
            timeutil.format_date(timeutil.today_utc())
            if clean_status == "needs_repair"
            else segment["next_due_on"]
        )
        store.update_stamped(
            actor,
            "status",
            "boundary_segment",
            records.record_id(segment),
            "UPDATE boundary_segments SET status = ?, next_due_on = ?, updated_at = ? WHERE id = ?",
            (clean_status, due),
            {"code": segment["code"], "from": segment["status"], "to": clean_status},
        )
    return terrain_boundary.get_segment(store.conn, code)
