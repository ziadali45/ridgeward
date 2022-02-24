"""Patrol members and their certifications."""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import audit, vocab
from ridgeward.errors import DuplicateError, NotFoundError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_date, format_datetime, now_utc, parse_date, today_utc
from ridgeward.validation import (
    escape_like,
    optional_text,
    require_choice,
    require_code,
    require_email,
    require_text,
)

MEMBER_FIELDS = ("code", "name", "role", "status", "phone", "email", "joined_on", "notes")
CERT_FIELDS = ("member_code", "kind", "issued_on", "expires_on", "issuer", "cert_number")


def _member_dict(row: sqlite3.Row) -> dict[str, object]:
    return {field: row[field] for field in ("id", *MEMBER_FIELDS, "created_at", "updated_at")}


def get_member(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    normalized = require_code(code, "member code")
    row = conn.execute("SELECT * FROM members WHERE code = ?", (normalized,)).fetchone()
    if row is None:
        raise NotFoundError(f"no member with code {normalized}", code="member_not_found")
    return _member_dict(row)


def member_id(conn: sqlite3.Connection, code: str) -> int:
    member = get_member(conn, code)
    return int(str(member["id"]))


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
    clean_code = require_code(code, "member code")
    clean_name = require_text(name, "name", max_length=120)
    clean_role = require_choice(role, "role", vocab.MEMBER_ROLES)
    clean_status = require_choice(status, "status", vocab.MEMBER_STATUSES)
    clean_phone = optional_text(phone, "phone", max_length=40)
    clean_email = require_email(email)
    joined = parse_date(joined_on, "joined_on") if joined_on else today_utc()
    if joined > today_utc():
        raise ValidationError("joined_on must not be in the future", code="date_in_future")
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        existing = store.conn.execute(
            "SELECT id FROM members WHERE code = ?", (clean_code,)
        ).fetchone()
        if existing is not None:
            raise DuplicateError(
                f"member code {clean_code} already exists", code="duplicate_member_code"
            )
        cursor = store.conn.execute(
            "INSERT INTO members(code, name, role, status, phone, email, joined_on, "
            "notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_role,
                clean_status,
                clean_phone,
                clean_email,
                format_date(joined),
                clean_notes,
                stamp,
                stamp,
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        audit.record(store.conn, actor, "create", "member", new_id, {"code": clean_code})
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
        updates["name"] = require_text(name, "name", max_length=120)
    if role is not None:
        updates["role"] = require_choice(role, "role", vocab.MEMBER_ROLES)
    if status is not None:
        updates["status"] = require_choice(status, "status", vocab.MEMBER_STATUSES)
    if phone is not None:
        updates["phone"] = optional_text(phone, "phone", max_length=40)
    if email is not None:
        updates["email"] = require_email(email)
    if notes is not None:
        updates["notes"] = optional_text(notes, "notes")
    if not updates:
        raise ValidationError("nothing to update: pass at least one field", code="no_changes")
    with store.write_transaction():
        member = get_member(store.conn, code)
        assignments = ", ".join(f"{field} = ?" for field in updates)
        store.conn.execute(
            f"UPDATE members SET {assignments}, updated_at = ? WHERE id = ?",
            (*updates.values(), format_datetime(now_utc()), member["id"]),
        )
        audit.record(
            store.conn,
            actor,
            "update",
            "member",
            int(str(member["id"])),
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
    clean_status = require_choice(status, "status", vocab.MEMBER_STATUSES) if status else None
    clean_role = require_choice(role, "role", vocab.MEMBER_ROLES) if role else None
    pattern = f"%{escape_like(search.strip())}%" if search and search.strip() else None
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
    clean_kind = require_choice(kind, "kind", vocab.CERTIFICATION_KINDS)
    issued = parse_date(issued_on, "issued_on")
    expires = parse_date(expires_on, "expires_on")
    if expires <= issued:
        raise ValidationError(
            "expires_on must be after issued_on", code="certification_window_invalid"
        )
    clean_issuer = optional_text(issuer, "issuer", max_length=120)
    clean_number = optional_text(cert_number, "cert_number", max_length=64)
    with store.write_transaction():
        member = get_member(store.conn, member_code)
        overlap = store.conn.execute(
            "SELECT id FROM certifications WHERE member_id = ? AND kind = ? "
            "AND issued_on <= ? AND expires_on >= ?",
            (member["id"], clean_kind, format_date(expires), format_date(issued)),
        ).fetchone()
        if overlap is not None:
            raise DuplicateError(
                f"member {member['code']} already holds a {clean_kind} certification "
                "covering that window",
                code="duplicate_certification",
            )
        cursor = store.conn.execute(
            "INSERT INTO certifications(member_id, kind, issued_on, expires_on, issuer, "
            "cert_number, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                member["id"],
                clean_kind,
                format_date(issued),
                format_date(expires),
                clean_issuer,
                clean_number,
                format_datetime(now_utc()),
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        audit.record(
            store.conn,
            actor,
            "create",
            "certification",
            new_id,
            {"member": member["code"], "kind": clean_kind},
        )
    row = store.conn.execute(
        "SELECT c.*, m.code AS member_code FROM certifications c "
        "JOIN members m ON m.id = c.member_id WHERE c.id = ?",
        (new_id,),
    ).fetchone()
    return _cert_dict(row)


def _cert_dict(row: sqlite3.Row) -> dict[str, object]:
    return {
        "id": row["id"],
        "member_code": row["member_code"],
        "kind": row["kind"],
        "issued_on": row["issued_on"],
        "expires_on": row["expires_on"],
        "issuer": row["issuer"],
        "cert_number": row["cert_number"],
    }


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
        (member_pk, format_date(on_date), format_date(on_date)),
    ).fetchall()
    return {str(row["kind"]) for row in rows}
