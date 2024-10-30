"""Avalanche mission advancement, split from ``avalanche``.

Mission creation and listing stay there; driving a mission
through its statuses -- a recorded result to complete, a
reason to abort -- reads on its own.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.avalanche import get_mission
from ridgeward.errors import ValidationError
from ridgeward.store import Store


def advance_mission(
    store: Store,
    actor: str,
    code: str,
    new_status: str,
    *,
    at: str | None = None,
    result: str | None = None,
    crown_depth_cm: int | None = None,
    release_width_m: int | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_status = validation.require_choice(new_status, "status", vocab.MISSION_STATUSES)
    clean_result = validation.optional_choice(result, "result", vocab.MISSION_RESULTS)
    clean_crown = validation.optional_int(crown_depth_cm, "crown_depth_cm", minimum=0, maximum=1000)
    clean_width = validation.optional_int(
        release_width_m, "release_width_m", minimum=0, maximum=100000
    )
    clean_note = validation.optional_text(note, "note", max_length=1000)
    when = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    with store.write_transaction():
        mission = get_mission(store.conn, code)
        current = str(mission["status"])
        records.require_transition(
            vocab.MISSION_TRANSITIONS,
            current,
            clean_status,
            "control mission",
            str(mission["code"]),
        )
        if (
            when < timeutil.parse_stored_datetime(str(mission["planned_at"]))
            and clean_status != "aborted"
        ):
            raise ValidationError(
                "mission time must not precede planned_at", code="date_before_report"
            )
        if clean_status == "completed" and clean_result is None:
            raise ValidationError("completing a mission requires --result", code="missing_field")
        if clean_status == "aborted" and not clean_note:
            raise ValidationError("aborting a mission requires --note", code="missing_field")
        if clean_result is not None and clean_status != "completed":
            raise ValidationError(
                "a result can only be recorded when completing a mission", code="result_too_early"
            )
        started_at = (
            timeutil.format_datetime(when)
            if clean_status == "in_progress"
            else mission["started_at"]
        )
        completed_at = (
            timeutil.format_datetime(when)
            if clean_status in ("completed", "aborted")
            else mission["completed_at"]
        )
        notes = records.append_note(mission["notes"], clean_note)
        store.update_stamped(
            actor,
            "status",
            "control_mission",
            records.record_id(mission),
            "UPDATE control_missions SET status = ?, started_at = ?, completed_at = ?, "
            "result = COALESCE(?, result), crown_depth_cm = COALESCE(?, crown_depth_cm), "
            "release_width_m = COALESCE(?, release_width_m), notes = ?, updated_at = ? "
            "WHERE id = ?",
            (
                clean_status,
                started_at,
                completed_at,
                clean_result,
                clean_crown,
                clean_width,
                notes,
            ),
            {"code": mission["code"], "from": current, "to": clean_status, "result": clean_result},
        )
    return get_mission(store.conn, code)
