"""Work order status moves: assignment, blocking, completion.

Split from work_orders: creation and listing stay there;
the advance move enforces the single-assignee and
completion-cost rules stated in work_orders.
"""

from __future__ import annotations

from ridgeward import facilities, records, timeutil, validation
from ridgeward import vocab_facilities as vocab
from ridgeward.errors import ValidationError
from ridgeward.store import Store
from ridgeward.work_orders import get_work_order


def advance_work_order(
    store: Store,
    actor: str,
    code: str,
    *,
    status: str,
    blocked_reason: str = "",
    actual_cost_cents: int | None = None,
    completion_note: str = "",
    completed_on: str | None = None,
) -> dict[str, object]:
    """Move an order through its state machine with terminal gates."""
    clean_status = validation.require_choice(status, "status", vocab.WORK_STATUSES)
    clean_blocked = validation.optional_text(blocked_reason, "blocked_reason", max_length=300)
    clean_note = validation.optional_text(completion_note, "completion_note", max_length=500)
    with store.write_transaction():
        order = get_work_order(store.conn, code)
        records.require_transition(vocab.WORK_TRANSITIONS, order, clean_status, "work order")
        assignments = ["status = ?"]
        values: list[object] = [clean_status]
        if clean_status == "blocked":
            if not clean_blocked:
                raise ValidationError(
                    "a blocked work order needs --blocked-reason", code="blocked_reason_required"
                )
            assignments.append("blocked_reason = ?")
            values.append(clean_blocked)
        elif order["status"] == "blocked":
            assignments.append("blocked_reason = ''")
        if clean_status == "done":
            if actual_cost_cents is None:
                raise ValidationError(
                    "completing a work order needs --actual-cost-cents", code="actual_cost_required"
                )
            actual = validation.require_int(
                actual_cost_cents, "actual_cost_cents", minimum=0, maximum=vocab.MAX_COST_CENTS
            )
            if not clean_note:
                raise ValidationError(
                    "completing a work order needs --completion-note",
                    code="completion_note_required",
                )
            completed = facilities.require_not_future(
                facilities.parse_day(completed_on, "completed_on"), "completed_on"
            )
            if completed < timeutil.parse_stored_date(str(order["opened_on"])):
                raise ValidationError(
                    "completed_on must not precede opened_on", code="completed_before_opened"
                )
            assignments.extend(["actual_cost_cents = ?", "completion_note = ?", "completed_on = ?"])
            values.extend([actual, clean_note, timeutil.format_date(completed)])
        elif actual_cost_cents is not None or clean_note or completed_on:
            raise ValidationError(
                "actual cost and completion note belong to the done transition",
                code="conflicting_fields",
            )
        assignments.append("updated_at = ?")
        values.extend([timeutil.now_stamp(), order["id"]])
        store.execute_audited(
            actor,
            "status",
            "work_order",
            records.record_id(order),
            f"UPDATE work_orders SET {', '.join(assignments)} WHERE id = ?",
            tuple(values),
            {"code": order["code"], "status": clean_status},
        )
    return get_work_order(store.conn, code)
