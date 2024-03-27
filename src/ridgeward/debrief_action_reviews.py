"""Debrief action reviews and ageing reports.

debrief_actions owns the action lifecycle; this module holds
the independent progress reviews and the reports that read
them: overdue, owner workload, and stale actions."""

from __future__ import annotations

from datetime import timedelta

from ridgeward import members, records, timeutil, validation, vocab_debrief
from ridgeward.debrief_actions import get_action, list_actions
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_REVIEW_SELECT = (
    "SELECT r.id, x.code AS action_code, m.code AS reviewer_code, "
    "r.reviewed_at, r.verdict, r.note "
    "FROM debrief_action_reviews r JOIN debrief_actions x ON x.id = r.action_id "
    "JOIN members m ON m.id = r.reviewer_id "
)
_REVIEW_FIELDS = ("id", "action_code", "reviewer_code", "reviewed_at", "verdict", "note")


def overdue_actions(conn: records.Connection, *, as_of: str | None = None) -> dict[str, object]:
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    actions = list_actions(conn, as_of=timeutil.format_date(when))
    overdue = [action for action in actions if action["overdue"]]
    at_risk = [action for action in actions if action["blocked"]]
    aging = {label: 0 for label, _first, _last in vocab_debrief.AGING_BUCKETS}
    for action in overdue:
        days = int(str(action["days_overdue"]))
        for label, first, last in vocab_debrief.AGING_BUCKETS:
            if days >= first and (last is None or days <= last):
                aging[label] += 1
    return {
        "as_of": timeutil.format_date(when),
        "overdue_count": len(overdue),
        "at_risk_count": len(at_risk),
        "aging": aging,
        "overdue": overdue,
        "at_risk": at_risk,
    }


def owner_workload(
    conn: records.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    rows = conn.execute(
        "SELECT o.code AS owner_code, o.name AS owner_name, "
        "SUM(CASE WHEN x.status = 'open' THEN 1 ELSE 0 END) AS open_count, "
        "SUM(CASE WHEN x.status = 'in_progress' THEN 1 ELSE 0 END) AS in_progress_count, "
        "SUM(CASE WHEN x.status IN ('open', 'in_progress') AND x.due_on < ? "
        "THEN 1 ELSE 0 END) AS overdue_count, "
        "SUM(CASE WHEN x.status = 'done' THEN 1 ELSE 0 END) AS done_count, "
        "SUM(CASE WHEN x.status = 'dropped' THEN 1 ELSE 0 END) AS dropped_count, "
        "MIN(CASE WHEN x.status IN ('open', 'in_progress') THEN x.due_on END) "
        "AS next_due_on "
        "FROM debrief_actions x JOIN members o ON o.id = x.owner_id "
        "GROUP BY o.code, o.name",
        (timeutil.format_date(when),),
    ).fetchall()
    workload = [
        records.row_dict(
            row,
            (
                "owner_code",
                "owner_name",
                "open_count",
                "in_progress_count",
                "overdue_count",
                "done_count",
                "dropped_count",
                "next_due_on",
            ),
        )
        for row in rows
    ]
    for entry in workload:
        entry["active_count"] = int(str(entry["open_count"])) + int(str(entry["in_progress_count"]))
    workload.sort(key=lambda entry: (-int(str(entry["active_count"])), str(entry["owner_code"])))
    return workload


def add_review(
    store: Store,
    actor: str,
    *,
    action_code: str,
    reviewer_code: str,
    verdict: str,
    note: str | None = None,
    reviewed_at: str | None = None,
) -> dict[str, object]:
    clean_verdict = validation.require_choice(verdict, "verdict", vocab_debrief.REVIEW_VERDICTS)
    clean_note = validation.optional_text(note, "note", max_length=1000) if note else ""
    when = (
        timeutil.parse_datetime(reviewed_at, "reviewed_at") if reviewed_at else timeutil.now_utc()
    )
    if when > timeutil.now_utc():
        raise ValidationError("reviewed_at must not be in the future", code="date_in_future")
    with store.write_transaction():
        action = get_action(store.conn, action_code)
        if action["status"] not in vocab_debrief.ACTION_OPEN_STATUSES:
            raise ConflictError(
                f"action {action['code']} is {action['status']}; only open or "
                "in-progress actions take progress reviews",
                code="action_terminal",
            )
        reviewer = members.get_member(store.conn, reviewer_code)
        if reviewer["code"] == action["owner_code"]:
            raise ConflictError(
                f"reviewer {reviewer['code']} owns action {action['code']}; "
                "progress reviews must be independent of the owner",
                code="reviewer_is_owner",
            )
        new_id = store.insert_audited(
            actor,
            "add_review",
            "debrief_action",
            "INSERT INTO debrief_action_reviews(action_id, reviewer_id, reviewed_at, "
            "verdict, note, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                action["id"],
                reviewer["id"],
                timeutil.format_datetime(when),
                clean_verdict,
                clean_note,
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"code": action["code"], "reviewer": reviewer["code"], "verdict": clean_verdict},
        )
    row = store.conn.execute(_REVIEW_SELECT + "WHERE r.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _REVIEW_FIELDS)


def list_reviews(conn: records.Connection, action_code: str) -> list[dict[str, object]]:
    action = get_action(conn, action_code)
    rows = conn.execute(
        _REVIEW_SELECT + "WHERE r.action_id = ? ORDER BY r.reviewed_at, r.id",
        (action["id"],),
    ).fetchall()
    return [records.row_dict(row, _REVIEW_FIELDS) for row in rows]


def stale_actions(conn: records.Connection, *, as_of: str | None = None) -> list[dict[str, object]]:
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    horizon = when + timedelta(days=vocab_debrief.STALE_DUE_WITHIN_DAYS)
    stale: list[dict[str, object]] = []
    for action in list_actions(conn, as_of=timeutil.format_date(when)):
        if action["status"] not in vocab_debrief.ACTION_OPEN_STATUSES:
            continue
        if timeutil.parse_stored_date(str(action["due_on"])) > horizon:
            continue
        last_seen = action["last_reviewed_at"] or action["created_at"]
        silent_since = timeutil.parse_stored_datetime(str(last_seen)).date()
        silent_days = (when - silent_since).days
        if silent_days < vocab_debrief.STALE_REVIEW_DAYS:
            continue
        action["days_since_review"] = silent_days if action["last_reviewed_at"] else None
        action["days_without_review"] = silent_days
        stale.append(action)
    stale.sort(key=lambda action: (str(action["due_on"]), str(action["code"])))
    return stale
