"""Advancing debrief follow-up actions to their terminal states.

Split from debrief_actions, which keeps creation and listing.
Done requires evidence and dropped requires a reason, so neither
terminal state can be reached by clicking through; the transition
table in ``vocab_debrief`` states which moves are allowed.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab_debrief
from ridgeward.debrief_actions import get_action
from ridgeward.errors import ValidationError
from ridgeward.store import Store


def advance_action(
    store: Store,
    actor: str,
    code: str,
    status: str,
    *,
    evidence: str | None = None,
    reason: str | None = None,
    completed_on: str | None = None,
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_debrief.ACTION_STATUSES)
    clean_evidence = (
        validation.optional_text(evidence, "evidence", max_length=2000) if evidence else ""
    )
    clean_reason = validation.optional_text(reason, "reason", max_length=1000) if reason else ""
    completed = (
        timeutil.parse_date(completed_on, "completed_on") if completed_on else timeutil.today_utc()
    )
    if clean_status == "done" and not clean_evidence:
        raise ValidationError(
            "marking an action done requires --evidence describing the proof",
            code="evidence_required",
        )
    if clean_status == "dropped" and not clean_reason:
        raise ValidationError(
            "dropping an action requires --reason explaining why", code="drop_reason_required"
        )
    if clean_status == "done" and completed > timeutil.today_utc():
        raise ValidationError("completed_on must not be in the future", code="date_in_future")
    with store.write_transaction():
        action = get_action(store.conn, code)
        records.require_transition(vocab_debrief.ACTION_TRANSITIONS, action, clean_status, "action")
        store.update_stamped(
            actor,
            "advance",
            "debrief_action",
            records.record_id(action),
            "UPDATE debrief_actions SET status = ?, "
            "completed_on = CASE WHEN ? = 'done' THEN ? ELSE completed_on END, "
            "evidence = CASE WHEN ? = 'done' THEN ? ELSE evidence END, "
            "drop_reason = CASE WHEN ? = 'dropped' THEN ? ELSE drop_reason END, "
            "updated_at = ? WHERE id = ?",
            (
                clean_status,
                clean_status,
                timeutil.format_date(completed),
                clean_status,
                clean_evidence,
                clean_status,
                clean_reason,
            ),
            {"code": action["code"], "from": action["status"], "to": clean_status},
        )
    return get_action(store.conn, code)
