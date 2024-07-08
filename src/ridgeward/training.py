"""Training courses, sessions, attendance, and competency sign-offs.

Certification eligibility is derived, never stored: a member is eligible
for a certification kind when they attended a course for that kind and
passed a competency sign-off, both within the last twelve months. The
certification record itself is still issued through the cert commands.
"""

from __future__ import annotations

from ridgeward import members, records, timeutil, validation, vocab
from ridgeward.register_lists import listing
from ridgeward.store import Store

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
_SESSION_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code course_code course_title starts_at ends_at location "
    "instructor_member_code capacity enrolled_count"
)


get_course = records.code_getter(
    "SELECT * FROM courses WHERE code = ?", _COURSE_FIELDS, "course", "course_not_found"
)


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
    clean_code = validation.require_code(code, "course code")
    clean_title = validation.require_text(title, "title", max_length=160)
    clean_kind = validation.require_choice(
        certification_kind, "certification_kind", vocab.CERTIFICATION_KINDS
    )
    clean_duration = validation.require_int(
        duration_minutes, "duration_minutes", minimum=15, maximum=10080
    )
    clean_provider = validation.optional_text(provider, "provider", max_length=120)
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "courses", clean_code, "course", "duplicate_course_code"
        )
        store.insert_stamped(
            actor,
            "create",
            "course",
            "INSERT INTO courses(code, title, certification_kind, duration_minutes, "
            "provider, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (clean_code, clean_title, clean_kind, clean_duration, clean_provider),
            {"code": clean_code, "certification_kind": clean_kind},
        )
    return get_course(store.conn, clean_code)


list_courses = listing(
    "SELECT * FROM courses ",
    _COURSE_FIELDS,
    (("certification_kind", "certification_kind", vocab.CERTIFICATION_KINDS),),
    search_columns=(),
    order_by="code",
)


get_session = records.code_getter(
    _SESSION_SELECT + "WHERE s.code = ?", _SESSION_FIELDS, "course session", "session_not_found"
)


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
    clean_code = validation.require_code(code, "course session code")
    starts, ends = timeutil.event_window(
        starts_at, ends_at, message="ends_at must be after starts_at", code="session_window_invalid"
    )
    clean_location = validation.optional_text(location, "location", max_length=120)
    clean_capacity = validation.require_int(capacity, "capacity", minimum=1, maximum=500)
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
        store.insert_stamped(
            actor,
            "create",
            "course_session",
            "INSERT INTO course_sessions(code, course_id, starts_at, ends_at, location, "
            "instructor_member_id, capacity, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                records.record_id(course),
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends),
                clean_location,
                instructor_pk,
                clean_capacity,
            ),
            {"code": clean_code, "course": course["code"]},
        )
    return get_session(store.conn, clean_code)


def list_sessions(
    conn: records.Connection, *, course_code: str | None = None
) -> list[dict[str, object]]:
    course_pk = records.record_id(get_course(conn, course_code)) if course_code else None
    return records.list_rows(
        conn,
        _SESSION_SELECT + "WHERE (? IS NULL OR s.course_id = ?) ORDER BY s.starts_at, s.code",
        (course_pk, course_pk),
        _SESSION_FIELDS,
    )
