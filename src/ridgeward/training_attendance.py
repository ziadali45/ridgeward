"""Training attendance recording and listing.

Split from training: courses and sessions stay there; who
registered, attended, or scored lives here. Capacity is enforced
on registration, and a score exists only for attended members."""

from __future__ import annotations

from ridgeward import members, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.training import get_session


def record_attendance(
    store: Store,
    actor: str,
    *,
    session_code: str,
    member_code: str,
    status: str = "registered",
    score_percent: int | None = None,
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.ATTENDANCE_STATUSES)
    clean_score = validation.optional_int(score_percent, "score_percent", minimum=0, maximum=100)
    if clean_score is not None and clean_status != "attended":
        raise ValidationError(
            "a score can only be recorded for attended members", code="score_without_attendance"
        )
    stamp = timeutil.now_stamp()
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
            row_id = records.insert(
                store.conn,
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
        store.audit(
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
    conn: records.Connection, *, session_code: str | None = None, member_code: str | None = None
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
