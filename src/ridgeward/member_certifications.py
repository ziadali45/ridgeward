"""Member certifications: issue, list, and validity lookup.

A certification is a dated credential a member holds; role
gates across the patrol areas ask ``valid_certification_kinds``
which kinds are valid on a date, and overlapping windows for
one kind are refused so validity never has two answers. The
member register itself stays in ``members``.
"""

from __future__ import annotations

from datetime import date

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import DuplicateError, ValidationError
from ridgeward.members import get_member, member_id
from ridgeward.store import Store


def add_certification(
    store: Store,
    actor: str,
    *,
    member_code: str,
    kind: str,
    issued_on: str,
    expires_on: str,
    issuer: str = "",
    cert_number: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab.CERTIFICATION_KINDS)
    issued = timeutil.parse_date(issued_on, "issued_on")
    expires = timeutil.parse_date(expires_on, "expires_on")
    if expires <= issued:
        raise ValidationError(
            "expires_on must be after issued_on", code="certification_window_invalid"
        )
    clean_issuer = validation.optional_text(issuer, "issuer", max_length=120)
    clean_number = validation.optional_text(cert_number, "cert_number", max_length=64)
    with store.write_transaction():
        member = get_member(store.conn, member_code)
        overlap = store.conn.execute(
            "SELECT id FROM certifications WHERE member_id = ? AND kind = ? "
            "AND issued_on <= ? AND expires_on >= ?",
            (member["id"], clean_kind, timeutil.format_date(expires), timeutil.format_date(issued)),
        ).fetchone()
        if overlap is not None:
            raise DuplicateError(
                f"member {member['code']} already holds a {clean_kind} certification "
                "covering that window",
                code="duplicate_certification",
            )
        new_id = store.insert_audited(
            actor,
            "create",
            "certification",
            "INSERT INTO certifications(member_id, kind, issued_on, expires_on, issuer, "
            "cert_number, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                member["id"],
                clean_kind,
                timeutil.format_date(issued),
                timeutil.format_date(expires),
                clean_issuer,
                clean_number,
                timeutil.now_stamp(),
            ),
            {"member": member["code"], "kind": clean_kind},
        )
    row = store.conn.execute(
        "SELECT c.*, m.code AS member_code FROM certifications c "
        "JOIN members m ON m.id = c.member_id WHERE c.id = ?",
        (new_id,),
    ).fetchone()
    return _cert_dict(row)


def _cert_dict(row: records.Row) -> dict[str, object]:
    return records.row_dict(
        row, ("id", "member_code", "kind", "issued_on", "expires_on", "issuer", "cert_number")
    )


def list_certifications(
    conn: records.Connection, *, member_code: str | None = None
) -> list[dict[str, object]]:
    member_filter = member_id(conn, member_code) if member_code else None
    rows = conn.execute(
        "SELECT c.*, m.code AS member_code FROM certifications c "
        "JOIN members m ON m.id = c.member_id "
        "WHERE (? IS NULL OR c.member_id = ?) ORDER BY m.code, c.kind, c.expires_on",
        (member_filter, member_filter),
    ).fetchall()
    return [_cert_dict(row) for row in rows]


def valid_certification_kinds(conn: records.Connection, member_pk: int, on_date: date) -> set[str]:
    rows = conn.execute(
        "SELECT DISTINCT kind FROM certifications WHERE member_id = ? "
        "AND issued_on <= ? AND expires_on >= ?",
        (member_pk, timeutil.format_date(on_date), timeutil.format_date(on_date)),
    ).fetchall()
    return {str(row["kind"]) for row in rows}
