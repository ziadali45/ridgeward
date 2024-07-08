"""Patrol members and their certifications."""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import ValidationError
from ridgeward.store import Store

MEMBER_FIELDS = ("code", "name", "role", "status", "phone", "email", "joined_on", "notes")


def _member_dict(row: records.Row) -> dict[str, object]:
    return records.row_dict(row, ("id", *MEMBER_FIELDS, "created_at", "updated_at"))


def get_member(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, "SELECT * FROM members WHERE code = ?", code, "member", "member_not_found"
    )
    return _member_dict(row)


def active_member(
    conn: records.Connection, code: str, label: str, *, error_code: str = "member_not_active"
) -> dict[str, object]:
    """A member who may take a role: exists and is currently active.

    Areas whose refusal names the role (forecast author/reviewer)
    pass their own stable error code; the rule is the same.
    """
    member = get_member(conn, code)
    records.require_status(member, "active", label, error_code)
    return member


def active_member_id(conn: records.Connection, code: str, label: str) -> int:
    """The id of a member who may take a role: exists and is active."""
    return records.record_id(active_member(conn, code, label))


def member_id(conn: records.Connection, code: str) -> int:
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
    updates = validation.collect_updates(
        ("name", name, validation.text("name", 120)),
        ("role", role, validation.choice("role", vocab.MEMBER_ROLES)),
        ("status", status, validation.choice("status", vocab.MEMBER_STATUSES)),
        ("phone", phone, validation.optional("phone", 40)),
        ("email", email, validation.require_email),
        ("notes", notes, validation.optional("notes")),
    )
    if not updates:
        raise ValidationError("nothing to update: pass at least one field", code="no_changes")
    with store.write_transaction():
        member = get_member(store.conn, code)
        assignments = ", ".join(f"{field} = ?" for field in updates)
        store.update_stamped(
            actor,
            "update",
            "member",
            records.record_id(member),
            f"UPDATE members SET {assignments}, updated_at = ? WHERE id = ?",
            tuple(updates.values()),
            {"code": member["code"], "fields": sorted(updates)},
        )
    return get_member(store.conn, code)


def list_members(
    conn: records.Connection,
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
