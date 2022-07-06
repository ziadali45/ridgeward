"""Patrol members and their certifications."""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, DuplicateError, ValidationError
from ridgeward.store import Store

MEMBER_FIELDS = ("code", "name", "role", "status", "phone", "email", "joined_on", "notes")
CERT_FIELDS = ("member_code", "kind", "issued_on", "expires_on", "issuer", "cert_number")


def _member_dict(row: sqlite3.Row) -> dict[str, object]:
    return records.row_dict(row, ("id", *MEMBER_FIELDS, "created_at", "updated_at"))


def get_member(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, "SELECT * FROM members WHERE code = ?", code, "member", "member_not_found"
    )
    return _member_dict(row)


def active_member(
    conn: sqlite3.Connection, code: str, label: str, *, error_code: str = "member_not_active"
) -> dict[str, object]:
    """A member who may take a role: exists and is currently active.

    Areas whose refusal names the role (forecast author/reviewer)
    pass their own stable error code; the rule is the same.
    """
    member = get_member(conn, code)
    if member["status"] != "active":
        raise ConflictError(
            f"{label} {member['code']} is {member['status']}, not active",
            code=error_code,
        )
    return member


def active_member_id(conn: sqlite3.Connection, code: str, label: str) -> int:
    """The id of a member who may take a role: exists and is active."""
    return records.record_id(active_member(conn, code, label))


def member_id(conn: sqlite3.Connection, code: str) -> int:
    member = get_member(conn, code)
    return records.record_id(member)


def create_member(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    role: str,
    status: str = "active",
    phone: str = "",
    email: str = "",
    joined_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "member code")
    clean_name = validation.require_text(name, "name", max_length=120)
    clean_role = validation.require_choice(role, "role", vocab.MEMBER_ROLES)
    clean_status = validation.require_choice(status, "status", vocab.MEMBER_STATUSES)
    clean_phone = validation.optional_text(phone, "phone", max_length=40)
    clean_email = validation.require_email(email)
    joined = timeutil.parse_date(joined_on, "joined_on") if joined_on else timeutil.today_utc()
    if joined > timeutil.today_utc():
        raise ValidationError("joined_on must not be in the future", code="date_in_future")
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "members", clean_code, label="member", error_code="duplicate_member_code"
        )
        store.insert_register(
            actor,
            "member",
            "INSERT INTO members(code, name, role, status, phone, email, joined_on, "
            "notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_role,
                clean_status,
                clean_phone,
                clean_email,
                timeutil.format_date(joined),
                clean_notes,
            ),
            clean_code,
        )
    return get_member(store.conn, clean_code)


def update_member(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    role: str | None = None,
    status: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    updates: dict[str, str] = {}
    if name is not None:
        updates["name"] = validation.require_text(name, "name", max_length=120)
    if role is not None:
        updates["role"] = validation.require_choice(role, "role", vocab.MEMBER_ROLES)
    if status is not None:
        updates["status"] = validation.require_choice(status, "status", vocab.MEMBER_STATUSES)
    if phone is not None:
        updates["phone"] = validation.optional_text(phone, "phone", max_length=40)
    if email is not None:
        updates["email"] = validation.require_email(email)
    if notes is not None:
        updates["notes"] = validation.optional_text(notes, "notes")
    if not updates:
        raise ValidationError("nothing to update: pass at least one field", code="no_changes")
    with store.write_transaction():
        member = get_member(store.conn, code)
        assignments = ", ".join(f"{field} = ?" for field in updates)
        store.conn.execute(
            f"UPDATE members SET {assignments}, updated_at = ? WHERE id = ?",
            (*updates.values(), timeutil.now_stamp(), member["id"]),
        )
        store.audit(
            actor,
            "update",
            "member",
            records.record_id(member),
            {"code": member["code"], "fields": sorted(updates)},
        )
    return get_member(store.conn, code)


def list_members(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    role: str | None = None,
    search: str | None = None,
    limit: int = 200,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.MEMBER_STATUSES)
    clean_role = validation.optional_choice(role, "role", vocab.MEMBER_ROLES)
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        "SELECT * FROM members WHERE (? IS NULL OR status = ?) "
        "AND (? IS NULL OR role = ?) "
        "AND (? IS NULL OR name LIKE ? ESCAPE '\\' OR code LIKE ? ESCAPE '\\') "
        "ORDER BY code LIMIT ?",
        (clean_status, clean_status, clean_role, clean_role, pattern, pattern, pattern, limit),
    ).fetchall()
    return [_member_dict(row) for row in rows]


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


def _cert_dict(row: sqlite3.Row) -> dict[str, object]:
    return records.row_dict(
        row, ("id", "member_code", "kind", "issued_on", "expires_on", "issuer", "cert_number")
    )


def list_certifications(
    conn: sqlite3.Connection, *, member_code: str | None = None
) -> list[dict[str, object]]:
    member_filter = member_id(conn, member_code) if member_code else None
    rows = conn.execute(
        "SELECT c.*, m.code AS member_code FROM certifications c "
        "JOIN members m ON m.id = c.member_id "
        "WHERE (? IS NULL OR c.member_id = ?) ORDER BY m.code, c.kind, c.expires_on",
        (member_filter, member_filter),
    ).fetchall()
    return [_cert_dict(row) for row in rows]


def valid_certification_kinds(conn: sqlite3.Connection, member_pk: int, on_date: date) -> set[str]:
    rows = conn.execute(
        "SELECT DISTINCT kind FROM certifications WHERE member_id = ? "
        "AND issued_on <= ? AND expires_on >= ?",
        (member_pk, timeutil.format_date(on_date), timeutil.format_date(on_date)),
    ).fetchall()
    return {str(row["kind"]) for row in rows}
