"""Guest feedback and complaints with exact SLA deadlines.

Every report lands with a channel, a category, and a severity;
the severity fixes whole response and resolution SLA hours counted
from receipt (critical 2/24, high 8/72, normal 24/168, low
72/336), stored as exact deadline timestamps at intake. A first
response is recorded once and judged against its deadline in whole
minutes. Escalation raises the level (at most three) with a
reason. Closing is earned: a complaint cannot close until a
response stands, and a satisfaction score, when the guest gives
one, is a whole 1 to 5 recorded at close.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from ridgeward import guest_common as gc
from ridgeward import records, timeutil, validation
from ridgeward import vocab_guest as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SELECT = "SELECT f.* FROM guest_feedback f "
_FIELDS_TEXT = (
    "id code kind channel category severity guest_name contact summary received_at "
    "response_due_at resolution_due_at status responded_at response_text "
    "escalation_level escalated_at escalation_reason closed_at satisfaction_score notes"
)
_FIELDS: tuple[str, ...] = tuple(_FIELDS_TEXT.split())


def _feedback_dict(row: sqlite3.Row) -> dict[str, object]:
    feedback = records.row_dict(row, _FIELDS)
    received = gc.stored_datetime(feedback["received_at"])
    responded = feedback["responded_at"]
    closed = feedback["closed_at"]
    feedback["response_delay_minutes"] = (
        gc.minutes_between(received, gc.stored_datetime(responded)) if responded else None
    )
    feedback["response_within_sla"] = (
        str(responded) <= str(feedback["response_due_at"]) if responded else None
    )
    feedback["resolution_minutes"] = (
        gc.minutes_between(received, gc.stored_datetime(closed)) if closed else None
    )
    feedback["closed_within_sla"] = (
        str(closed) <= str(feedback["resolution_due_at"]) if closed else None
    )
    return feedback


def get_feedback(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SELECT + "WHERE f.code = ?", code, "guest feedback", "feedback_not_found"
    )
    return _feedback_dict(row)


def record_feedback(
    store: Store,
    actor: str,
    code: str,
    *,
    channel: str,
    category: str,
    guest_name: str,
    summary: str,
    kind: str = "complaint",
    severity: str = "normal",
    contact: str = "",
    received_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "feedback code")
    clean_kind = validation.require_choice(kind, "kind", vocab.FEEDBACK_KINDS)
    clean_channel = validation.require_choice(channel, "channel", vocab.FEEDBACK_CHANNELS)
    clean_category = validation.require_choice(category, "category", vocab.FEEDBACK_CATEGORIES)
    clean_severity = validation.require_choice(severity, "severity", vocab.SEVERITIES)
    received = gc.past_datetime(received_at, "received_at")
    response_due = received + timedelta(hours=vocab.SLA_RESPONSE_HOURS[clean_severity])
    resolution_due = received + timedelta(hours=vocab.SLA_RESOLUTION_HOURS[clean_severity])
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "guest_feedback", clean_code, "guest feedback", "duplicate_feedback_code"
        )
        store.insert_register(
            actor,
            "guest_feedback",
            "INSERT INTO guest_feedback(code, kind, channel, category, severity, "
            "guest_name, contact, summary, received_at, response_due_at, "
            "resolution_due_at, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)",
            (
                clean_code,
                clean_kind,
                clean_channel,
                clean_category,
                clean_severity,
                validation.require_text(guest_name, "guest_name", max_length=160),
                validation.optional_text(contact, "contact", max_length=200),
                validation.require_text(summary, "summary", max_length=500),
                timeutil.format_datetime(received),
                timeutil.format_datetime(response_due),
                timeutil.format_datetime(resolution_due),
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_feedback(store.conn, clean_code)


def list_feedback(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    category: str | None = None,
    severity: str | None = None,
    channel: str | None = None,
    overdue_only: bool = False,
    as_of: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    equals: tuple[tuple[str, object], ...] = (
        ("f.status", validation.optional_choice(status, "status", vocab.FEEDBACK_STATUSES)),
        ("f.kind", validation.optional_choice(kind, "kind", vocab.FEEDBACK_KINDS)),
        ("f.category", validation.optional_choice(category, "category", vocab.FEEDBACK_CATEGORIES)),
        ("f.severity", validation.optional_choice(severity, "severity", vocab.SEVERITIES)),
        ("f.channel", validation.optional_choice(channel, "channel", vocab.FEEDBACK_CHANNELS)),
    )
    rows = records.filtered_rows(
        conn,
        _SELECT,
        _FIELDS,
        equals,
        search_pattern=validation.search_pattern(search),
        search_columns=("f.code", "f.guest_name", "f.summary"),
        order_by="f.code",
        mapper=_feedback_dict,
    )
    if not overdue_only:
        return rows
    moment = gc.as_of_datetime(as_of)
    return [row for row in rows if _is_overdue(row, moment)]


def _is_overdue(feedback: dict[str, object], as_of: datetime) -> bool:
    """Unclosed past a deadline: unanswered response, or resolution."""
    if feedback["status"] == "closed":
        return False
    stamp = timeutil.format_datetime(as_of)
    response_breach = feedback["responded_at"] is None and str(feedback["response_due_at"]) < stamp
    return response_breach or str(feedback["resolution_due_at"]) < stamp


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
        gc.transition(
            store,
            actor,
            table="guest_feedback",
            entity="guest_feedback",
            record=feedback,
            action="respond",
            updates={
                "status": "responded",
                "responded_at": timeutil.format_datetime(responded),
                "response_text": clean_response,
            },
            detail={"code": feedback["code"], "severity": feedback["severity"]},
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
        gc.transition(
            store,
            actor,
            table="guest_feedback",
            entity="guest_feedback",
            record=feedback,
            action="escalate",
            updates={
                "status": "escalated",
                "escalation_level": level + 1,
                "escalated_at": timeutil.format_datetime(escalated),
                "escalation_reason": clean_reason,
            },
            detail={"code": feedback["code"], "escalation_level": level + 1},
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
        gc.transition(
            store,
            actor,
            table="guest_feedback",
            entity="guest_feedback",
            record=feedback,
            action="close",
            updates={
                "status": "closed",
                "closed_at": timeutil.format_datetime(closed),
                "satisfaction_score": score,
            },
            detail={"code": feedback["code"], "satisfaction_score": score},
        )
    return get_feedback(store.conn, code)
