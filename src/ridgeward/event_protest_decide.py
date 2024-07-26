"""Deciding an event protest with an audited amendment.

Split from ``event_protests``, which keeps filing protests
inside the window and listing them. The jury upholds a
protest only with a concrete amendment, which lands on
the result in the same transaction; either decision is
final and cannot be decided again.
"""

from __future__ import annotations

from ridgeward import event_results, records, timeutil, validation
from ridgeward import vocab_events as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.event_protests import get_protest
from ridgeward.store import Store


def decide_protest(
    store: Store,
    actor: str,
    code: str,
    *,
    decision: str,
    outcome: str | None = None,
    finish_time_ms: int | None = None,
    at: str | None = None,
    decision_notes: str | None = None,
) -> dict[str, object]:
    """Uphold with an amendment, or reject; the decision is final."""
    clean_decision = validation.require_choice(decision, "decision", vocab.PROTEST_DECISIONS)
    clean_outcome = validation.optional_choice(outcome, "outcome", vocab.RESULT_OUTCOMES)
    when = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    notes = validation.optional_text(decision_notes, "decision_notes", max_length=500)
    with store.write_transaction():
        protest = get_protest(store.conn, code)
        if protest["status"] != "filed":
            raise ConflictError(
                f"protest {protest['code']} was already {protest['status']}",
                code="protest_already_decided",
            )
        if when < timeutil.parse_stored_datetime(str(protest["filed_at"])):
            raise ValidationError(
                f"decision at {timeutil.format_datetime(when)} is before the "
                f"protest was filed {protest['filed_at']}",
                code="decision_before_filing",
            )
        amended_outcome: str | None = None
        amended_ms: int | None = None
        if clean_decision == "rejected":
            if clean_outcome is not None or finish_time_ms is not None:
                raise ValidationError(
                    "a rejected protest amends nothing; drop the amendment",
                    code="amendment_not_allowed",
                )
        else:
            result = event_results.get_result(store.conn, str(protest["entry_code"]))
            if result is None:  # pragma: no cover - filing required one
                raise ConflictError("the protested result is gone", code="result_missing")
            amended_outcome = clean_outcome or str(result["outcome"])
            if amended_outcome == "finished" and finish_time_ms is None:
                kept = result["finish_time_ms"]
                amended_ms = int(str(kept)) if kept is not None else None
            else:
                amended_ms = event_results.result_shape(amended_outcome, finish_time_ms)
            if amended_outcome == result["outcome"] and amended_ms == result["finish_time_ms"]:
                raise ValidationError(
                    "an upheld protest must actually amend the result",
                    code="amendment_no_change",
                )
            store.update_stamped(
                actor,
                "amend",
                "event_result",
                records.record_id(result),
                "UPDATE event_results SET outcome = ?, finish_time_ms = ?, "
                "amendments = amendments + 1, updated_at = ? WHERE id = ?",
                (amended_outcome, amended_ms),
                {
                    "entry": protest["entry_code"],
                    "protest": protest["code"],
                    "from_outcome": result["outcome"],
                    "to_outcome": amended_outcome,
                    "from_finish_time_ms": result["finish_time_ms"],
                    "to_finish_time_ms": amended_ms,
                },
            )
        store.update_stamped(
            actor,
            "decide",
            "event_protest",
            records.record_id(protest),
            "UPDATE event_protests SET status = ?, decided_at = ?, "
            "decision_notes = ?, amended_outcome = ?, "
            "amended_finish_time_ms = ?, updated_at = ? WHERE id = ?",
            (
                clean_decision,
                timeutil.format_datetime(when),
                notes,
                amended_outcome,
                amended_ms,
            ),
            {"code": protest["code"], "decision": clean_decision},
        )
    decided = get_protest(store.conn, code)
    decided["result"] = event_results.get_result(store.conn, str(decided["entry_code"]))
    return decided
