"""Guest feedback actions: respond, escalate, close.

Split from ``guest_feedback``: the open-feedback transitions
and their overdue rules; recording and fetching feedback
stay there."""

from __future__ import annotations

from ridgeward import guest_common as gc
from ridgeward import (
    timeutil,
    validation,
)
from ridgeward import vocab_guest as vocab
from ridgeward.errors import (
    ConflictError,
    ValidationError,
)
from ridgeward.guest_feedback import (
    _transition,
    get_feedback,
)
from ridgeward.store import Store


def _require_open(feedback: dict[str, object], action: str) -> None:
    if feedback["status"] == "closed":
        raise ConflictError(
            f"guest feedback {feedback['code']} is closed and cannot be {action}",
            code="feedback_closed",
        )


def respond_feedback(
    store: Store,
    actor: str,
    code: str,
    *,
    response_text: str,
    at: str | None = None,
) -> dict[str, object]:
    """Record the first response; its delay is judged against the SLA."""
    clean_response = validation.require_text(response_text, "response_text", max_length=1000)
    responded = gc.past_datetime(at, "at")
    with store.write_transaction():
        feedback = get_feedback(store.conn, code)
        _require_open(feedback, "responded to")
        if feedback["responded_at"] is not None:
            raise ConflictError(
                f"guest feedback {feedback['code']} already has a response recorded "
                f"at {feedback['responded_at']}",
                code="already_responded",
            )
        gc.require_not_before(
            responded, gc.stored_datetime(feedback["received_at"]), "at", "received_at"
        )
        _transition(
            store,
            actor,
            feedback,
            {
                "status": "responded",
                "responded_at": timeutil.format_datetime(responded),
                "response_text": clean_response,
            },
            {"code": feedback["code"], "severity": feedback["severity"]},
            "respond",
        )
    return get_feedback(store.conn, code)


def escalate_feedback(
    store: Store,
    actor: str,
    code: str,
    *,
    reason: str,
    at: str | None = None,
) -> dict[str, object]:
    """Raise the escalation level, at most three, with a stated reason."""
    clean_reason = validation.require_text(reason, "reason", max_length=500)
    escalated = gc.past_datetime(at, "at")
    with store.write_transaction():
        feedback = get_feedback(store.conn, code)
        _require_open(feedback, "escalated")
        level = gc.num(feedback, "escalation_level")
        if level >= vocab.MAX_ESCALATION_LEVEL:
            raise ConflictError(
                f"guest feedback {feedback['code']} is already at escalation "
                f"level {vocab.MAX_ESCALATION_LEVEL}",
                code="escalation_limit_reached",
            )
        gc.require_not_before(
            escalated, gc.stored_datetime(feedback["received_at"]), "at", "received_at"
        )
        _transition(
            store,
            actor,
            feedback,
            {
                "status": "escalated",
                "escalation_level": level + 1,
                "escalated_at": timeutil.format_datetime(escalated),
                "escalation_reason": clean_reason,
            },
            {"code": feedback["code"], "escalation_level": level + 1},
            "escalate",
        )
    return get_feedback(store.conn, code)


def close_feedback(
    store: Store,
    actor: str,
    code: str,
    *,
    at: str | None = None,
    satisfaction_score: int | None = None,
) -> dict[str, object]:
    """Close a report; a complaint first needs its response recorded."""
    score = validation.optional_int(
        satisfaction_score,
        "satisfaction_score",
        minimum=vocab.MIN_SATISFACTION_SCORE,
        maximum=vocab.MAX_SATISFACTION_SCORE,
    )
    closed = gc.past_datetime(at, "at")
    with store.write_transaction():
        feedback = get_feedback(store.conn, code)
        _require_open(feedback, "closed")
        if feedback["kind"] == "complaint" and feedback["responded_at"] is None:
            raise ConflictError(
                f"complaint {feedback['code']} cannot close before a response is recorded",
                code="response_required",
            )
        gc.require_not_before(
            closed, gc.stored_datetime(feedback["received_at"]), "at", "received_at"
        )
        if feedback["responded_at"] is not None:
            gc.require_not_before(
                closed, gc.stored_datetime(feedback["responded_at"]), "at", "responded_at"
            )
        if score is None and feedback["kind"] == "complaint":
            raise ValidationError(
                f"closing complaint {feedback['code']} requires --satisfaction-score",
                code="satisfaction_score_required",
            )
        _transition(
            store,
            actor,
            feedback,
            {
                "status": "closed",
                "closed_at": timeutil.format_datetime(closed),
                "satisfaction_score": score,
            },
            {"code": feedback["code"], "satisfaction_score": score},
            "close",
        )
    return get_feedback(store.conn, code)
