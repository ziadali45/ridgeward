"""Training courses, sessions, attendance, and competency sign-offs.

Certification eligibility is derived, never stored: a member is eligible
for a certification kind when they attended a course for that kind and
passed a competency sign-off, both within the last twelve months. The
certification record itself is still issued through the cert commands.
"""

from __future__ import annotations

import sqlite3

from ridgeward import audit, members, records, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import (
    format_datetime,
    now_utc,
    parse_datetime,
)
from ridgeward.validation import (
    optional_int,
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
)

ELIGIBILITY_WINDOW_DAYS = 365
_COURSE_FIELDS = ("id", "code", "title", "certification_kind", "duration_minutes", "provider")
_SESSION_SELECT = (
    "SELECT s.*, c.code AS course_code, c.title AS course_title, "
    "i.code AS instructor_member_code, "
    "(SELECT COUNT(*) FROM attendance a WHERE a.session_id = s.id "
    " AND a.status IN ('registered', 'attended')) AS enrolled_count "
    "FROM course_sessions s JOIN courses c ON c.id = s.course_id "
    "LEFT JOIN members i ON i.id = s.instructor_member_id "
)
_SESSION_FIELDS = (
    "id",
    "code",
    "course_code",
    "course_title",
    "starts_at",
    "ends_at",
    "location",
    "instructor_member_code",
    "capacity",
    "enrolled_count",
)


def get_course(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, "SELECT * FROM courses WHERE code = ?", code, "course", "course_not_found"
    )
    return records.row_dict(row, _COURSE_FIELDS)


def create_course(
    store: Store,
    actor: str,
    *,
    code: str,
    title: str,
    certification_kind: str,
    duration_minutes: int,
    provider: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "course code")
    clean_title = require_text(title, "title", max_length=160)
    clean_kind = require_choice(certification_kind, "certification_kind", vocab.CERTIFICATION_KINDS)
    clean_duration = require_int(duration_minutes, "duration_minutes", minimum=15, maximum=10080)
    clean_provider = optional_text(provider, "provider", max_length=120)
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "courses", clean_code, "course", "duplicate_course_code"
        )
        cursor = store.conn.execute(
            "INSERT INTO courses(code, title, certification_kind, duration_minutes, "
            "provider, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (clean_code, clean_title, clean_kind, clean_duration, clean_provider, stamp, stamp),
        )
        audit.record(
            store.conn,
            actor,
            "create",
            "course",
            int(cursor.lastrowid or 0),
            {"code": clean_code, "certification_kind": clean_kind},
        )
    return get_course(store.conn, clean_code)


def list_courses(
    conn: sqlite3.Connection, *, certification_kind: str | None = None
) -> list[dict[str, object]]:
    clean_kind = (
        require_choice(certification_kind, "certification_kind", vocab.CERTIFICATION_KINDS)
        if certification_kind
        else None
    )
    rows = conn.execute(
        "SELECT * FROM courses WHERE (? IS NULL OR certification_kind = ?) ORDER BY code",
        (clean_kind, clean_kind),
    ).fetchall()
    return [records.row_dict(row, _COURSE_FIELDS) for row in rows]


def get_session(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SESSION_SELECT + "WHERE s.code = ?", code, "course session", "session_not_found"
    )
    return records.row_dict(row, _SESSION_FIELDS)


def create_session(
    store: Store,
    actor: str,
    *,
    code: str,
    course_code: str,
    starts_at: str,
    ends_at: str,
    location: str = "",
    instructor_member_code: str | None = None,
    capacity: int = 20,
) -> dict[str, object]:
    clean_code = require_code(code, "course session code")
    starts = parse_datetime(starts_at, "starts_at")
    ends = parse_datetime(ends_at, "ends_at")
    if ends <= starts:
        raise ValidationError("ends_at must be after starts_at", code="session_window_invalid")
    clean_location = optional_text(location, "location", max_length=120)
    clean_capacity = require_int(capacity, "capacity", minimum=1, maximum=500)
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        course = get_course(store.conn, course_code)
        instructor_pk = (
            records.record_id(members.get_member(store.conn, instructor_member_code))
            if instructor_member_code
            else None
        )
        records.ensure_code_available(
            store.conn, "course_sessions", clean_code, "course session", "duplicate_session_code"
        )
        cursor = store.conn.execute(
            "INSERT INTO course_sessions(code, course_id, starts_at, ends_at, location, "
            "instructor_member_id, capacity, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                records.record_id(course),
                format_datetime(starts),
                format_datetime(ends),
                clean_location,
                instructor_pk,
                clean_capacity,
                stamp,
                stamp,
            ),
        )
        audit.record(
            store.conn,
            actor,
            "create",
            "course_session",
            int(cursor.lastrowid or 0),
            {"code": clean_code, "course": course["code"]},
        )
    return get_session(store.conn, clean_code)


def list_sessions(
    conn: sqlite3.Connection, *, course_code: str | None = None
) -> list[dict[str, object]]:
    course_pk = records.record_id(get_course(conn, course_code)) if course_code else None
    rows = conn.execute(
        _SESSION_SELECT + "WHERE (? IS NULL OR s.course_id = ?) ORDER BY s.starts_at, s.code",
        (course_pk, course_pk),
    ).fetchall()
    return [records.row_dict(row, _SESSION_FIELDS) for row in rows]


def record_attendance(
    store: Store,
    actor: str,
    *,
    session_code: str,
    member_code: str,
    status: str = "registered",
    score_percent: int | None = None,
) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.ATTENDANCE_STATUSES)
    clean_score = optional_int(score_percent, "score_percent", minimum=0, maximum=100)
    if clean_score is not None and clean_status != "attended":
        raise ValidationError(
            "a score can only be recorded for attended members", code="score_without_attendance"
        )
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        session = get_session(store.conn, session_code)
        member = members.get_member(store.conn, member_code)
        if member["status"] == "inactive":
            raise ConflictError(f"member {member['code']} is inactive", code="member_not_active")
        existing = store.conn.execute(
            "SELECT id, status FROM attendance WHERE session_id = ? AND member_id = ?",
            (records.record_id(session), records.record_id(member)),
        ).fetchone()
        if (
            existing is None
            and clean_status in ("registered", "attended")
            and int(str(session["enrolled_count"])) >= int(str(session["capacity"]))
        ):
            raise ConflictError(
                f"session {session['code']} is full at {session['capacity']} places",
                code="session_full",
            )
        if existing is not None:
            store.conn.execute(
                "UPDATE attendance SET status = ?, score_percent = ?, updated_at = ? WHERE id = ?",
                (clean_status, clean_score, stamp, int(existing["id"])),
            )
            row_id = int(existing["id"])
        else:
            cursor = store.conn.execute(
                "INSERT INTO attendance(session_id, member_id, status, score_percent, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    records.record_id(session),
                    records.record_id(member),
                    clean_status,
                    clean_score,
                    stamp,
                    stamp,
                ),
            )
            row_id = int(cursor.lastrowid or 0)
        audit.record(
            store.conn,
            actor,
            "attendance",
            "course_session",
            records.record_id(session),
            {"session": session["code"], "member": member["code"], "status": clean_status},
        )
    row = store.conn.execute(
        "SELECT a.*, s.code AS session_code, m.code AS member_code FROM attendance a "
        "JOIN course_sessions s ON s.id = a.session_id "
        "JOIN members m ON m.id = a.member_id WHERE a.id = ?",
        (row_id,),
    ).fetchone()
    return records.row_dict(row, ("id", "session_code", "member_code", "status", "score_percent"))


def list_attendance(
    conn: sqlite3.Connection, *, session_code: str | None = None, member_code: str | None = None
) -> list[dict[str, object]]:
    session_pk = records.record_id(get_session(conn, session_code)) if session_code else None
    member_pk = records.record_id(members.get_member(conn, member_code)) if member_code else None
    rows = conn.execute(
        "SELECT a.*, s.code AS session_code, m.code AS member_code FROM attendance a "
        "JOIN course_sessions s ON s.id = a.session_id "
        "JOIN members m ON m.id = a.member_id "
        "WHERE (? IS NULL OR a.session_id = ?) AND (? IS NULL OR a.member_id = ?) "
        "ORDER BY s.starts_at, m.code",
        (session_pk, session_pk, member_pk, member_pk),
    ).fetchall()
    fields = ("id", "session_code", "member_code", "status", "score_percent")
    return [records.row_dict(row, fields) for row in rows]
