"""Follow-up actions from debriefs, and independent progress reviews.

An action is a commitment a debrief makes: one owner, one due date,
optionally linked to the lesson that prompted it. Actions are created
while the debrief is held or after it closes, never for a debrief
that has not met. Done requires evidence and dropped requires a
reason, so neither terminal state can be reached by clicking through.
Reviews come from someone other than the owner; the latest verdict is
what the overdue, at-risk, and stale reports read.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from ridgeward import debriefs, members, records, timeutil, validation, vocab_debrief
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.store import Store

_ACTION_SELECT = (
    "SELECT x.*, d.code AS debrief_code, i.code AS incident_code, "
    "o.code AS owner_code, "
    "(SELECT r.verdict FROM debrief_action_reviews r WHERE r.action_id = x.id "
    "ORDER BY r.reviewed_at DESC, r.id DESC LIMIT 1) AS latest_verdict, "
    "(SELECT MAX(r.reviewed_at) FROM debrief_action_reviews r "
    "WHERE r.action_id = x.id) AS last_reviewed_at, "
    "(SELECT COUNT(*) FROM debrief_action_reviews r WHERE r.action_id = x.id) "
    "AS review_count "
    "FROM debrief_actions x JOIN debriefs d ON d.id = x.debrief_id "
    "JOIN incidents i ON i.id = d.incident_id "
    "JOIN members o ON o.id = x.owner_id "
)
_ACTION_FIELDS = (
    "id",
    "code",
    "debrief_code",
    "incident_code",
    "lesson_id",
    "title",
    "owner_code",
    "due_on",
    "priority",
    "status",
    "completed_on",
    "evidence",
    "drop_reason",
    "latest_verdict",
    "last_reviewed_at",
    "review_count",
    "created_at",
)
_REVIEW_SELECT = (
    "SELECT r.id, x.code AS action_code, m.code AS reviewer_code, "
    "r.reviewed_at, r.verdict, r.note "
    "FROM debrief_action_reviews r JOIN debrief_actions x ON x.id = r.action_id "
    "JOIN members m ON m.id = r.reviewer_id "
)
_REVIEW_FIELDS = ("id", "action_code", "reviewer_code", "reviewed_at", "verdict", "note")


def _enrich(action: dict[str, object], as_of: date) -> dict[str, object]:
    due = timeutil.parse_stored_date(str(action["due_on"]))
    open_ended = action["status"] in vocab_debrief.ACTION_OPEN_STATUSES
    action["overdue"] = open_ended and due < as_of
    action["days_overdue"] = (as_of - due).days if action["overdue"] else 0
    action["due_in_days"] = (due - as_of).days
    action["blocked"] = open_ended and action["latest_verdict"] == "blocked"
    return action


def get_action(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _ACTION_SELECT + "WHERE x.code = ?", code, "action", "action_not_found"
    )
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    return _enrich(records.row_dict(row, _ACTION_FIELDS), when)


def create_action(
    store: Store,
    actor: str,
    *,
    code: str,
    debrief_code: str,
    title: str,
    owner_code: str,
    due_on: str,
    priority: str = "normal",
    lesson_id: int | None = None,
) -> dict[str, object]:
    clean_code = validation.require_code(code, "action code")
    clean_title = validation.require_text(title, "title", max_length=200)
    clean_priority = validation.require_choice(
        priority, "priority", vocab_debrief.ACTION_PRIORITIES
    )
    due = timeutil.parse_date(due_on, "due_on")
    clean_lesson = validation.optional_int(lesson_id, "lesson_id", minimum=1)
    with store.write_transaction():
        debrief = debriefs.get_debrief(store.conn, debrief_code)
        if debrief["status"] not in ("held", "closed"):
            raise ConflictError(
                f"debrief {debrief['code']} is {debrief['status']}; actions are "
                "created only once a debrief has been held",
                code="action_requires_held_debrief",
            )
        owner = members.get_member(store.conn, owner_code)
        if owner["status"] != "active":
            raise ConflictError(
                f"owner {owner['code']} is {owner['status']}, not active",
                code="member_not_active",
            )
        if clean_lesson is not None:
            lesson = store.conn.execute(
                "SELECT debrief_id FROM debrief_lessons WHERE id = ?", (clean_lesson,)
            ).fetchone()
            if lesson is None:
                raise NotFoundError(f"no lesson with id {clean_lesson}", code="lesson_not_found")
            if int(lesson["debrief_id"]) != records.record_id(debrief):
                raise ConflictError(
                    f"lesson {clean_lesson} does not belong to debrief {debrief['code']}",
                    code="lesson_not_in_debrief",
                )
        records.ensure_code_available(
            store.conn, "debrief_actions", clean_code, "action", "duplicate_action_code"
        )
        store.insert_audited(
            actor,
            "create",
            "debrief_action",
            "INSERT INTO debrief_actions(code, debrief_id, lesson_id, title, owner_id, "
            "due_on, priority, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)",
            (
                clean_code,
                debrief["id"],
                clean_lesson,
                clean_title,
                owner["id"],
                timeutil.format_date(due),
                clean_priority,
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"code": clean_code, "debrief": debrief["code"], "owner": owner["code"]},
        )
    return get_action(store.conn, clean_code)


def list_actions(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    owner_code: str | None = None,
    debrief_code: str | None = None,
    priority: str | None = None,
    overdue_only: bool = False,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_debrief.ACTION_STATUSES)
    clean_priority = validation.optional_choice(
        priority, "priority", vocab_debrief.ACTION_PRIORITIES
    )
    owner_pk = members.member_id(conn, owner_code) if owner_code else None
    debrief_pk = (
        records.record_id(debriefs.get_debrief(conn, debrief_code)) if debrief_code else None
    )
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    rows = conn.execute(
        _ACTION_SELECT + "WHERE (? IS NULL OR x.status = ?) AND (? IS NULL OR x.owner_id = ?) "
        "AND (? IS NULL OR x.debrief_id = ?) AND (? IS NULL OR x.priority = ?) "
        "ORDER BY x.due_on, x.code",
        (
            clean_status,
            clean_status,
            owner_pk,
            owner_pk,
            debrief_pk,
            debrief_pk,
            clean_priority,
            clean_priority,
        ),
    ).fetchall()
    found = [_enrich(records.row_dict(row, _ACTION_FIELDS), when) for row in rows]
    found.sort(
        key=lambda action: (
            str(action["due_on"]),
            vocab_debrief.ACTION_PRIORITY_RANK[str(action["priority"])],
            str(action["code"]),
        )
    )
    if overdue_only:
        found = [action for action in found if action["overdue"]]
    return found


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
        records.require_transition(
            vocab_debrief.ACTION_TRANSITIONS,
            str(action["status"]),
            clean_status,
            "action",
            str(action["code"]),
        )
        store.conn.execute(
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
                timeutil.now_stamp(),
                action["id"],
            ),
        )
        store.audit(
            actor,
            "advance",
            "debrief_action",
            records.record_id(action),
            {"code": action["code"], "from": action["status"], "to": clean_status},
        )
    return get_action(store.conn, code)


def overdue_actions(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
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
    conn: sqlite3.Connection, *, as_of: str | None = None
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


def list_reviews(conn: sqlite3.Connection, action_code: str) -> list[dict[str, object]]:
    action = get_action(conn, action_code)
    rows = conn.execute(
        _REVIEW_SELECT + "WHERE r.action_id = ? ORDER BY r.reviewed_at, r.id",
        (action["id"],),
    ).fetchall()
    return [records.row_dict(row, _REVIEW_FIELDS) for row in rows]


def stale_actions(conn: sqlite3.Connection, *, as_of: str | None = None) -> list[dict[str, object]]:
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
