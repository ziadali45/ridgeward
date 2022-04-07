"""Competency sign-offs and derived certification eligibility."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import members, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.training import ELIGIBILITY_WINDOW_DAYS


def record_signoff(
    store: Store,
    actor: str,
    *,
    member_code: str,
    certification_kind: str,
    assessor_member_code: str,
    result: str,
    signed_off_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(
        certification_kind, "certification_kind", vocab.CERTIFICATION_KINDS
    )
    clean_result = validation.require_choice(result, "result", vocab.SIGNOFF_RESULTS)
    signed = (
        timeutil.parse_date(signed_off_on, "signed_off_on")
        if signed_off_on
        else timeutil.today_utc()
    )
    if signed > timeutil.today_utc():
        raise ValidationError("signed_off_on must not be in the future", code="date_in_future")
    clean_notes = validation.optional_text(notes, "notes", max_length=1000)
    with store.write_transaction():
        member = members.get_member(store.conn, member_code)
        assessor = members.get_member(store.conn, assessor_member_code)
        if records.record_id(member) == records.record_id(assessor):
            raise ValidationError(
                "a member cannot sign off their own competency", code="self_signoff"
            )
        held = members.valid_certification_kinds(store.conn, records.record_id(assessor), signed)
        if clean_kind not in held:
            raise ConflictError(
                f"assessor {assessor['code']} does not hold valid {clean_kind} "
                f"certification on {signed.isoformat()}",
                code="certification_not_valid",
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO competency_signoffs(member_id, certification_kind, "
            "assessor_member_id, signed_off_on, result, notes, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(member),
                clean_kind,
                records.record_id(assessor),
                timeutil.format_date(signed),
                clean_result,
                clean_notes,
                timeutil.now_stamp(),
            ),
        )
        store.audit(
            actor,
            "signoff",
            "member",
            records.record_id(member),
            {"member": member["code"], "kind": clean_kind, "result": clean_result},
        )
    row = store.conn.execute(
        "SELECT s.*, m.code AS member_code, a.code AS assessor_member_code "
        "FROM competency_signoffs s JOIN members m ON m.id = s.member_id "
        "JOIN members a ON a.id = s.assessor_member_id WHERE s.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(
        row,
        (
            "id",
            "member_code",
            "certification_kind",
            "assessor_member_code",
            "signed_off_on",
            "result",
            "notes",
        ),
    )


def certification_eligibility(
    conn: sqlite3.Connection, *, certification_kind: str | None = None, as_of: str | None = None
) -> list[dict[str, object]]:
    """Members with recent attendance plus a passing sign-off, per kind."""
    clean_kind = (
        validation.require_choice(
            certification_kind, "certification_kind", vocab.CERTIFICATION_KINDS
        )
        if certification_kind
        else None
    )
    base = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    window_start = base - timedelta(days=ELIGIBILITY_WINDOW_DAYS)
    rows = conn.execute(
        "SELECT m.code AS member_code, c.certification_kind, "
        "MAX(date(s.starts_at)) AS last_attended_on, "
        "(SELECT MAX(so.signed_off_on) FROM competency_signoffs so "
        " WHERE so.member_id = m.id AND so.certification_kind = c.certification_kind "
        " AND so.result = 'pass' AND so.signed_off_on >= ? AND so.signed_off_on <= ?) "
        " AS last_pass_on, "
        "EXISTS (SELECT 1 FROM certifications cert WHERE cert.member_id = m.id "
        " AND cert.kind = c.certification_kind AND cert.issued_on <= ? "
        " AND cert.expires_on >= ?) AS already_certified "
        "FROM attendance a JOIN course_sessions s ON s.id = a.session_id "
        "JOIN courses c ON c.id = s.course_id JOIN members m ON m.id = a.member_id "
        "WHERE a.status = 'attended' AND date(s.starts_at) >= ? AND date(s.starts_at) <= ? "
        "AND (? IS NULL OR c.certification_kind = ?) AND m.status = 'active' "
        "GROUP BY m.id, c.certification_kind HAVING last_pass_on IS NOT NULL "
        "ORDER BY c.certification_kind, m.code",
        (
            timeutil.format_date(window_start),
            timeutil.format_date(base),
            timeutil.format_date(base),
            timeutil.format_date(base),
            timeutil.format_date(window_start),
            timeutil.format_date(base),
            clean_kind,
            clean_kind,
        ),
    ).fetchall()
    result = []
    for row in rows:
        entry = dict(row)
        entry["already_certified"] = bool(entry["already_certified"])
        entry["eligible"] = True
        result.append(entry)
    return result
