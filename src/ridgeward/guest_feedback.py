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

from datetime import datetime, timedelta
from functools import partial

from ridgeward import guest_common as gc
from ridgeward import records, timeutil, validation
from ridgeward import vocab_guest as vocab
from ridgeward.register_lists import listing
from ridgeward.store import Store

_SELECT = "SELECT f.* FROM guest_feedback f "
_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code kind channel category severity guest_name contact summary received_at "
    "response_due_at resolution_due_at status responded_at response_text "
    "escalation_level escalated_at escalation_reason closed_at satisfaction_score notes"
)

_transition = partial(records.audited_update, table="guest_feedback", entity="guest_feedback")


def _feedback_dict(row: records.Row) -> dict[str, object]:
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


def get_feedback(conn: records.Connection, code: str) -> dict[str, object]:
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


def _overdue_postprocess(
    _conn: records.Connection, rows: list[dict[str, object]], kw: dict[str, object]
) -> list[dict[str, object]]:
    if not kw["overdue_only"]:
        return rows
    as_of = kw["as_of"]
    moment = gc.as_of_datetime(as_of if isinstance(as_of, str) else None)
    return [row for row in rows if _is_overdue(row, moment)]


def _is_overdue(feedback: dict[str, object], as_of: datetime) -> bool:
    """Unclosed past a deadline: unanswered response, or resolution."""
    if feedback["status"] == "closed":
        return False
    stamp = timeutil.format_datetime(as_of)
    response_breach = feedback["responded_at"] is None and str(feedback["response_due_at"]) < stamp
    return response_breach or str(feedback["resolution_due_at"]) < stamp


list_feedback = listing(
    _SELECT,
    _FIELDS,
    (
        ("status", "f.status", vocab.FEEDBACK_STATUSES),
        ("kind", "f.kind", vocab.FEEDBACK_KINDS),
        ("category", "f.category", vocab.FEEDBACK_CATEGORIES),
        ("severity", "f.severity", vocab.SEVERITIES),
        ("channel", "f.channel", vocab.FEEDBACK_CHANNELS),
    ),
    search_columns=("f.code", "f.guest_name", "f.summary"),
    mapper=_feedback_dict,
    postprocess=_overdue_postprocess,
    extra_defaults={"overdue_only": False, "as_of": None},
)
