"""Debrief lifecycle moves: hold, cancel, and gated closing.

Split from ``debriefs``: closing needs a summary, a quorum
including the facilitator, and either a recorded lesson or an
explicit statement that there were none. Scheduling and
listing stay in ``debriefs``.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab_debrief
from ridgeward.debriefs import get_debrief
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store


def _checked_debrief(conn: records.Connection, code: str, target: str) -> dict[str, object]:
    """Fetch a debrief and refuse a lifecycle move it cannot make."""
    debrief = get_debrief(conn, code)
    records.require_transition(vocab_debrief.DEBRIEF_TRANSITIONS, debrief, target, "debrief")
    return debrief


def hold_debrief(
    store: Store,
    actor: str,
    code: str,
    *,
    held_at: str | None = None,
    summary: str | None = None,
) -> dict[str, object]:
    when = timeutil.parse_datetime(held_at, "held_at") if held_at else timeutil.now_utc()
    if when > timeutil.now_utc():
        raise ValidationError("held_at must not be in the future", code="date_in_future")
    clean_summary = (
        validation.optional_text(summary, "summary", max_length=4000) if summary else None
    )
    with store.write_transaction():
        debrief = _checked_debrief(store.conn, code, "held")
        store.execute_audited(
            actor,
            "hold",
            "debrief",
            records.record_id(debrief),
            "UPDATE debriefs SET status = 'held', held_at = ?, "
            "summary = COALESCE(?, summary), updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(when), clean_summary, timeutil.now_stamp(), debrief["id"]),
            {"code": debrief["code"], "held_at": timeutil.format_datetime(when)},
        )
    return get_debrief(store.conn, code)


def cancel_debrief(store: Store, actor: str, code: str, *, reason: str) -> dict[str, object]:
    clean_reason = validation.require_text(reason, "reason", max_length=500)
    with store.write_transaction():
        debrief = _checked_debrief(store.conn, code, "cancelled")
        store.execute_audited(
            actor,
            "cancel",
            "debrief",
            records.record_id(debrief),
            "UPDATE debriefs SET status = 'cancelled', cancelled_at = ?, "
            "cancel_reason = ?, updated_at = ? WHERE id = ?",
            (timeutil.now_stamp(), clean_reason, timeutil.now_stamp(), debrief["id"]),
            {"code": debrief["code"], "reason": clean_reason},
        )
    return get_debrief(store.conn, code)


def _close_blockers(
    conn: records.Connection, debrief: dict[str, object], summary: str, no_lessons: str
) -> list[str]:
    blockers: list[str] = []
    if not summary.strip():
        blockers.append("summary is blank")
    attended = conn.execute(
        "SELECT m.code AS member_code FROM debrief_attendees a "
        "JOIN members m ON m.id = a.member_id "
        "WHERE a.debrief_id = ? AND a.attended = 1",
        (debrief["id"],),
    ).fetchall()
    present = {str(row["member_code"]) for row in attended}
    if len(present) < vocab_debrief.DEBRIEF_QUORUM:
        blockers.append(
            f"quorum not met: {len(present)} attended, need at least {vocab_debrief.DEBRIEF_QUORUM}"
        )
    if debrief["facilitator_code"] not in present:
        blockers.append(f"facilitator {debrief['facilitator_code']} not marked attended")
    if int(str(debrief["lesson_count"])) == 0 and not no_lessons.strip():
        blockers.append("no lessons recorded and no no-lessons statement given")
    return blockers


def close_debrief(
    store: Store,
    actor: str,
    code: str,
    *,
    summary: str | None = None,
    no_lessons: str | None = None,
) -> dict[str, object]:
    clean_summary = (
        validation.optional_text(summary, "summary", max_length=4000) if summary else None
    )
    clean_no_lessons = (
        validation.optional_text(no_lessons, "no_lessons", max_length=1000) if no_lessons else None
    )
    with store.write_transaction():
        debrief = _checked_debrief(store.conn, code, "closed")
        final_summary = clean_summary if clean_summary is not None else str(debrief["summary"])
        final_no_lessons = (
            clean_no_lessons
            if clean_no_lessons is not None
            else str(debrief["no_lessons_statement"])
        )
        blockers = _close_blockers(store.conn, debrief, final_summary, final_no_lessons)
        if blockers:
            raise ConflictError(
                f"debrief {debrief['code']} cannot close: " + "; ".join(blockers),
                code="debrief_close_blocked",
            )
        store.execute_audited(
            actor,
            "close",
            "debrief",
            records.record_id(debrief),
            "UPDATE debriefs SET status = 'closed', closed_at = ?, summary = ?, "
            "no_lessons_statement = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.now_stamp(),
                final_summary,
                final_no_lessons,
                timeutil.now_stamp(),
                debrief["id"],
            ),
            {
                "code": debrief["code"],
                "lessons": debrief["lesson_count"],
                "attended": debrief["attended_count"],
            },
        )
    return get_debrief(store.conn, code)
