"""Instructors: patrol members seconded to teach at the ski school.

An instructor is one member (unique) with a teaching certification
level, the languages they can teach in, and the disciplines they can
teach. Only an active member may be registered, and only an active
instructor whose member record is still active may take a booking:
standing a member down on patrol also stands them down here.
"""

from __future__ import annotations

import sqlite3

from ridgeward import members, records, school_common, timeutil, validation, vocab_school
from ridgeward.errors import ConflictError
from ridgeward.store import Store

_SELECT = (
    "SELECT i.*, m.code AS member_code, m.name AS member_name, "
    "m.status AS member_status, "
    "(SELECT COUNT(*) FROM lesson_bookings b WHERE b.instructor_id = i.id) "
    "AS bookings_total, "
    "(SELECT COUNT(*) FROM lesson_bookings b WHERE b.instructor_id = i.id "
    "AND b.status IN ('booked', 'confirmed')) AS bookings_live, "
    "(SELECT COUNT(*) FROM lesson_bookings b WHERE b.instructor_id = i.id "
    "AND b.status = 'completed') AS lessons_completed, "
    "(SELECT COALESCE(SUM(b.students_count), 0) FROM lesson_bookings b "
    "WHERE b.instructor_id = i.id AND b.status = 'completed') "
    "AS students_taught, "
    "(SELECT COALESCE(SUM(s.duration_minutes), 0) FROM ("
    "SELECT DISTINCT b.starts_at, p.duration_minutes FROM lesson_bookings b "
    "JOIN lesson_products p ON p.id = b.product_id "
    "WHERE b.instructor_id = i.id AND b.status = 'completed') s) "
    "AS minutes_taught "
    "FROM school_instructors i JOIN members m ON m.id = i.member_id "
)
_FIELDS = (
    "id",
    "code",
    "member_code",
    "member_name",
    "member_status",
    "cert_level",
    "languages",
    "disciplines",
    "status",
    "bookings_total",
    "bookings_live",
    "lessons_completed",
    "students_taught",
    "minutes_taught",
    "notes",
)

get_instructor = records.code_getter(
    _SELECT + "WHERE i.code = ?", _FIELDS, "instructor", "instructor_not_found"
)


def _teachable(instructor: dict[str, object]) -> bool:
    return instructor["status"] == "active" and instructor["member_status"] == "active"


def create_instructor(
    store: Store,
    actor: str,
    *,
    code: str,
    member_code: str,
    cert_level: str,
    languages: str,
    disciplines: str,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "instructor code")
    clean_cert = validation.require_choice(cert_level, "cert_level", vocab_school.CERT_LEVELS)
    clean_languages = school_common.csv_choices(languages, "languages", vocab_school.LANGUAGES)
    clean_disciplines = school_common.csv_choices(
        disciplines, "disciplines", vocab_school.DISCIPLINES
    )
    with store.write_transaction():
        member = members.active_member(store.conn, member_code, "instructor member")
        records.ensure_code_available(
            store.conn, "school_instructors", clean_code, "instructor", "duplicate_instructor_code"
        )
        existing = store.conn.execute(
            "SELECT code FROM school_instructors WHERE member_id = ?", (member["id"],)
        ).fetchone()
        if existing is not None:
            raise ConflictError(
                f"member {member['code']} already teaches as instructor {existing[0]}",
                code="member_already_instructor",
            )
        store.insert_register(
            actor,
            "school_instructor",
            "INSERT INTO school_instructors(code, member_id, cert_level, languages, "
            "disciplines, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                clean_code,
                member["id"],
                clean_cert,
                clean_languages,
                clean_disciplines,
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_instructor(store.conn, clean_code)


def list_instructors(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    cert_level: str | None = None,
    discipline: str | None = None,
    language: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_school.INSTRUCTOR_STATUSES)
    clean_cert = validation.optional_choice(cert_level, "cert_level", vocab_school.CERT_LEVELS)
    clean_discipline = validation.optional_choice(
        discipline, "discipline", vocab_school.DISCIPLINES
    )
    clean_language = validation.optional_choice(language, "language", vocab_school.LANGUAGES)
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _SELECT + "WHERE (? IS NULL OR i.status = ?) AND (? IS NULL OR i.cert_level = ?) "
        "AND (? IS NULL OR ',' || i.disciplines || ',' LIKE '%,' || ? || ',%') "
        "AND (? IS NULL OR ',' || i.languages || ',' LIKE '%,' || ? || ',%') "
        "AND (? IS NULL OR i.code LIKE ? ESCAPE '\\' OR m.code LIKE ? ESCAPE '\\' "
        "OR m.name LIKE ? ESCAPE '\\') "
        "ORDER BY i.code",
        (clean_status,) * 2
        + (clean_cert,) * 2
        + (clean_discipline,) * 2
        + (clean_language,) * 2
        + (pattern,) * 4,
    ).fetchall()
    return [records.row_dict(row, _FIELDS) for row in rows]


def set_instructor_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_school.INSTRUCTOR_STATUSES)
    with store.write_transaction():
        instructor = get_instructor(store.conn, code)
        records.require_transition(
            vocab_school.INSTRUCTOR_TRANSITIONS,
            str(instructor["status"]),
            clean_status,
            "instructor",
            str(instructor["code"]),
        )
        if clean_status in ("inactive", "retired") and int(str(instructor["bookings_live"])) > 0:
            raise ConflictError(
                f"instructor {instructor['code']} still has "
                f"{instructor['bookings_live']} live booking(s); "
                "cancel or complete them first",
                code="instructor_has_live_bookings",
            )
        store.conn.execute(
            "UPDATE school_instructors SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), instructor["id"]),
        )
        store.audit(
            actor,
            "status",
            "school_instructor",
            records.record_id(instructor),
            {"code": instructor["code"], "from": instructor["status"], "to": clean_status},
        )
    return get_instructor(store.conn, code)


def require_teachable(
    conn: sqlite3.Connection, code: str, *, discipline: str, kind: str
) -> dict[str, object]:
    """An instructor who may take this lesson, or a typed refusal."""
    instructor = get_instructor(conn, code)
    if not _teachable(instructor):
        raise ConflictError(
            f"instructor {instructor['code']} is {instructor['status']} "
            f"(member {instructor['member_status']}) and cannot take bookings",
            code="instructor_not_active",
        )
    if not school_common.csv_contains(str(instructor["disciplines"]), discipline):
        raise ConflictError(
            f"instructor {instructor['code']} does not teach {discipline} "
            f"(teaches {instructor['disciplines']})",
            code="instructor_discipline_mismatch",
        )
    if kind == "race" and (
        vocab_school.CERT_RANK[str(instructor["cert_level"])] < vocab_school.RACE_MIN_CERT_RANK
    ):
        raise ConflictError(
            f"race coaching needs level2 or above; instructor "
            f"{instructor['code']} holds {instructor['cert_level']}",
            code="instructor_cert_too_low",
        )
    return instructor
