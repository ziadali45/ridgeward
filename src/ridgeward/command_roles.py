"""Command post role assignment and relief.

Split from ``command``: assigning and relieving post roles
and listing them; post creation and status stay there."""

from __future__ import annotations

from ridgeward import (
    members,
    records,
    timeutil,
    validation,
    vocab,
)
from ridgeward.command import (
    _ROLE_FIELDS,
    _ROLE_SELECT,
    get_post,
    require_active_post,
)
from ridgeward.errors import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from ridgeward.store import Store


def assign_role(
    store: Store,
    actor: str,
    *,
    post_code: str,
    role: str,
    member_code: str | None = None,
    agency: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_role = validation.require_choice(role, "role", vocab.COMMAND_ROLES)
    clean_agency = validation.optional_text(agency, "agency", max_length=120)
    clean_notes = validation.optional_text(notes, "notes")
    if not member_code and not clean_agency:
        raise ValidationError(
            "a command role needs a member or an agency", code="role_holder_required"
        )
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        post = require_active_post(store.conn, post_code)
        holder = store.conn.execute(
            "SELECT id FROM command_roles WHERE post_id = ? AND role = ? AND relieved_at IS NULL",
            (post["id"], clean_role),
        ).fetchone()
        if holder is not None:
            raise ConflictError(
                f"role {clean_role} at {post['code']} is already held; relieve it first",
                code="command_role_held",
            )
        member_pk: int | None = None
        if member_code:
            member = members.get_member(store.conn, member_code)
            if member["status"] != "active":
                raise ConflictError(
                    f"member {member['code']} is {member['status']} and cannot hold a command role",
                    code="member_not_active",
                )
            if clean_role == "incident_commander" and member["role"] != "lead":
                raise ConflictError(
                    "the incident commander must be a lead member", code="commander_must_be_lead"
                )
            member_pk = records.record_id(member)
            busy = store.conn.execute(
                "SELECT role FROM command_roles WHERE post_id = ? AND member_id = ? "
                "AND relieved_at IS NULL",
                (post["id"], member_pk),
            ).fetchone()
            if busy is not None:
                raise ConflictError(
                    f"member {member['code']} already holds {busy['role']} at {post['code']}",
                    code="member_already_in_command",
                )
        new_id = store.insert_audited(
            actor,
            "assign_role",
            "command_post",
            "INSERT INTO command_roles(post_id, role, member_id, agency, assigned_at, "
            "notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (post["id"], clean_role, member_pk, clean_agency, stamp, clean_notes, stamp),
            {
                "code": post["code"],
                "role": clean_role,
                "member": member_code,
                "agency": clean_agency,
            },
            entity_id=records.record_id(post),
        )
    row = store.conn.execute(_ROLE_SELECT + "WHERE r.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _ROLE_FIELDS)


def relieve_role(store: Store, actor: str, *, post_code: str, role: str) -> dict[str, object]:
    clean_role = validation.require_choice(role, "role", vocab.COMMAND_ROLES)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        post = get_post(store.conn, post_code)
        row = store.conn.execute(
            _ROLE_SELECT + "WHERE r.post_id = ? AND r.role = ? AND r.relieved_at IS NULL",
            (post["id"], clean_role),
        ).fetchone()
        if row is None:
            raise NotFoundError(
                f"role {clean_role} at {post['code']} has no active holder",
                code="command_role_not_held",
            )
        store.execute_audited(
            actor,
            "relieve_role",
            "command_post",
            records.record_id(post),
            "UPDATE command_roles SET relieved_at = ? WHERE id = ?",
            (stamp, row["id"]),
            {"code": post["code"], "role": clean_role},
        )
    relieved = store.conn.execute(_ROLE_SELECT + "WHERE r.id = ?", (row["id"],)).fetchone()
    return records.row_dict(relieved, _ROLE_FIELDS)


def list_roles(
    conn: records.Connection, post_code: str, *, include_relieved: bool = False
) -> list[dict[str, object]]:
    post = get_post(conn, post_code)
    return records.list_rows(
        conn,
        _ROLE_SELECT + "WHERE r.post_id = ? AND (? OR r.relieved_at IS NULL) "
        "ORDER BY r.assigned_at, r.id",
        (post["id"], 1 if include_relieved else 0),
        _ROLE_FIELDS,
    )
