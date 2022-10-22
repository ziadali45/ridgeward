"""Lessons recorded while a debrief is held.

Lessons are the evidence a debrief produces: what the room learned,
classified by the system that produced it and how much it should
worry the next crew. They can only be recorded while the debrief is
held -- not scheduled, when nobody has met, and not closed, when the
record is settled. Follow-up actions may link back to one lesson.
"""

from __future__ import annotations

import sqlite3

from ridgeward import debriefs, members, records, timeutil, validation, vocab, vocab_debrief
from ridgeward.errors import ConflictError
from ridgeward.store import Store

_LESSON_SELECT = (
    "SELECT l.id, d.code AS debrief_code, i.code AS incident_code, "
    "i.severity AS incident_severity, l.category, l.severity, l.text, "
    "r.code AS recorded_by_code, l.created_at "
    "FROM debrief_lessons l JOIN debriefs d ON d.id = l.debrief_id "
    "JOIN incidents i ON i.id = d.incident_id "
    "JOIN members r ON r.id = l.recorded_by_id "
)
_LESSON_FIELDS_TEXT = (
    "id debrief_code incident_code incident_severity category severity text "
    "recorded_by_code created_at"
)
_LESSON_FIELDS: tuple[str, ...] = tuple(_LESSON_FIELDS_TEXT.split())


def _debrief_pk(conn: sqlite3.Connection, debrief_code: str | None) -> int | None:
    if not debrief_code:
        return None
    return records.record_id(debriefs.get_debrief(conn, debrief_code))


def add_lesson(
    store: Store,
    actor: str,
    *,
    debrief_code: str,
    category: str,
    severity: str,
    text: str,
    recorded_by_code: str,
) -> dict[str, object]:
    clean_category = validation.require_choice(
        category, "category", vocab_debrief.LESSON_CATEGORIES
    )
    clean_severity = validation.require_choice(
        severity, "severity", vocab_debrief.LESSON_SEVERITIES
    )
    clean_text = validation.require_text(text, "text", max_length=2000)
    with store.write_transaction():
        debrief = debriefs.get_debrief(store.conn, debrief_code)
        if debrief["status"] != "held":
            raise ConflictError(
                f"debrief {debrief['code']} is {debrief['status']}; lessons are "
                "recorded only while a debrief is held",
                code="lessons_require_held_debrief",
            )
        recorder = members.get_member(store.conn, recorded_by_code)
        new_id = store.insert_audited(
            actor,
            "add_lesson",
            "debrief",
            "INSERT INTO debrief_lessons(debrief_id, category, severity, text, "
            "recorded_by_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                debrief["id"],
                clean_category,
                clean_severity,
                clean_text,
                recorder["id"],
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"code": debrief["code"], "category": clean_category, "severity": clean_severity},
        )
    row = store.conn.execute(_LESSON_SELECT + "WHERE l.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _LESSON_FIELDS)


def list_lessons(
    conn: sqlite3.Connection,
    *,
    debrief_code: str | None = None,
    category: str | None = None,
    severity: str | None = None,
    incident_severity: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_category = validation.optional_choice(
        category, "category", vocab_debrief.LESSON_CATEGORIES
    )
    clean_severity = validation.optional_choice(
        severity, "severity", vocab_debrief.LESSON_SEVERITIES
    )
    clean_incident = validation.optional_choice(
        incident_severity, "incident_severity", vocab.INCIDENT_SEVERITIES
    )
    debrief_pk = (
        records.record_id(debriefs.get_debrief(conn, debrief_code)) if debrief_code else None
    )
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _LESSON_SELECT + "WHERE (? IS NULL OR l.debrief_id = ?) AND (? IS NULL OR l.category = ?) "
        "AND (? IS NULL OR l.severity = ?) AND (? IS NULL OR i.severity = ?) "
        "AND (? IS NULL OR l.text LIKE ? ESCAPE '\\') ORDER BY l.id",
        (
            debrief_pk,
            debrief_pk,
            clean_category,
            clean_category,
            clean_severity,
            clean_severity,
            clean_incident,
            clean_incident,
            pattern,
            pattern,
        ),
    ).fetchall()
    return [records.row_dict(row, _LESSON_FIELDS) for row in rows]


def lesson_summary(
    conn: sqlite3.Connection, *, debrief_code: str | None = None
) -> dict[str, object]:
    debrief_pk = (
        records.record_id(debriefs.get_debrief(conn, debrief_code)) if debrief_code else None
    )
    rows = conn.execute(
        "SELECT category, severity, COUNT(*) AS n FROM debrief_lessons "
        "WHERE (? IS NULL OR debrief_id = ?) GROUP BY category, severity",
        (debrief_pk, debrief_pk),
    ).fetchall()
    by_category = dict.fromkeys(vocab_debrief.LESSON_CATEGORIES, 0)
    by_severity = dict.fromkeys(vocab_debrief.LESSON_SEVERITIES, 0)
    for row in rows:
        by_category[str(row["category"])] += int(row["n"])
        by_severity[str(row["severity"])] += int(row["n"])
    return {
        "debrief_code": debrief_code.upper() if debrief_code else None,
        "total": sum(by_category.values()),
        "by_category": by_category,
        "by_severity": by_severity,
        "critical_lessons": by_severity["critical"],
    }
