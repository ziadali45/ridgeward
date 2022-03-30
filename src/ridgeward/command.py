"""Incident command system: posts, roles, periods, and resource orders.

One active command post per incident; each command role has at most one
unrelieved holder, and a member holds at most one active role per post.
Operational periods are numbered sequentially, never overlap, and a
period cannot close while objectives are still open. Resource orders
move through an explicit state machine; filled and cancelled are
terminal. Multi-agency holders are recorded by agency name when they
are not patrol members.
"""

from __future__ import annotations

import sqlite3

from ridgeward import incidents, members, records, vocab
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import now_stamp
from ridgeward.validation import (
    optional_choice,
    optional_text,
    require_choice,
    require_code,
    require_text,
)

_POST_SELECT = (
    "SELECT p.*, i.code AS incident_code FROM command_posts p "
    "JOIN incidents i ON i.id = p.incident_id "
)
_POST_FIELDS = (
    "id",
    "code",
    "incident_code",
    "name",
    "location",
    "status",
    "established_at",
    "demobilized_at",
    "notes",
)
_ROLE_SELECT = (
    "SELECT r.*, p.code AS post_code, m.code AS member_code FROM command_roles r "
    "JOIN command_posts p ON p.id = r.post_id LEFT JOIN members m ON m.id = r.member_id "
)
_ROLE_FIELDS = (
    "id",
    "post_code",
    "role",
    "member_code",
    "agency",
    "assigned_at",
    "relieved_at",
    "notes",
)
_ORDER_SELECT = (
    "SELECT o.*, p.code AS post_code FROM resource_orders o "
    "JOIN command_posts p ON p.id = o.post_id "
)
_ORDER_FIELDS = (
    "id",
    "code",
    "post_code",
    "kind",
    "description",
    "quantity",
    "priority",
    "status",
    "needed_by",
    "filled_at",
    "notes",
)


def get_post(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _POST_SELECT + "WHERE p.code = ?", code, "command post", "command_post_not_found"
    )
    return records.row_dict(row, _POST_FIELDS)


def create_post(
    store: Store,
    actor: str,
    *,
    code: str,
    incident_code: str,
    name: str,
    location: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "command post code")
    clean_name = require_text(name, "name", max_length=160)
    clean_location = optional_text(location, "location", max_length=200)
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        incident = incidents.get_incident(store.conn, incident_code)
        if incident["status"] in ("resolved", "cancelled"):
            raise ConflictError(
                f"incident {incident['code']} is {incident['status']} and takes no command post",
                code="incident_terminal",
            )
        records.ensure_code_available(
            store.conn,
            "command_posts",
            clean_code,
            label="command post",
            error_code="duplicate_command_post_code",
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO command_posts(code, incident_id, name, location, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, 'planned', ?, ?, ?)",
            (
                clean_code,
                records.record_id(incident),
                clean_name,
                clean_location,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(
            actor,
            "create",
            "command_post",
            new_id,
            {"code": clean_code, "incident": incident["code"]},
        )
    return get_post(store.conn, clean_code)


def set_post_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.COMMAND_POST_STATUSES)
    stamp = now_stamp()
    with store.write_transaction():
        post = get_post(store.conn, code)
        records.require_transition(
            vocab.COMMAND_POST_TRANSITIONS,
            str(post["status"]),
            clean_status,
            "command post",
            str(post["code"]),
        )
        if clean_status == "active":
            clash = store.conn.execute(
                "SELECT code FROM command_posts WHERE incident_id = "
                "(SELECT incident_id FROM command_posts WHERE code = ?) "
                "AND status = 'active' AND code != ?",
                (post["code"], post["code"]),
            ).fetchone()
            if clash is not None:
                raise ConflictError(
                    f"incident {post['incident_code']} already has active command post "
                    f"{clash['code']}",
                    code="command_post_already_active",
                )
            store.conn.execute(
                "UPDATE command_posts SET status = ?, established_at = ?, updated_at = ? "
                "WHERE id = ?",
                (clean_status, stamp, stamp, post["id"]),
            )
        else:
            open_orders = store.conn.execute(
                "SELECT COUNT(*) AS n FROM resource_orders WHERE post_id = ? "
                "AND status IN ('requested', 'approved', 'ordered')",
                (post["id"],),
            ).fetchone()
            if int(open_orders["n"]) > 0:
                raise ConflictError(
                    f"command post {post['code']} still has {open_orders['n']} open "
                    "resource order(s); fill or cancel them before demobilizing",
                    code="open_resource_orders",
                )
            store.conn.execute(
                "UPDATE command_posts SET status = ?, demobilized_at = ?, updated_at = ? "
                "WHERE id = ?",
                (clean_status, stamp, stamp, post["id"]),
            )
            store.conn.execute(
                "UPDATE command_roles SET relieved_at = ? WHERE post_id = ? "
                "AND relieved_at IS NULL",
                (stamp, post["id"]),
            )
        store.audit(
            actor,
            "status",
            "command_post",
            records.record_id(post),
            {"code": post["code"], "from": post["status"], "to": clean_status},
        )
    return get_post(store.conn, code)


def list_posts(
    conn: sqlite3.Connection, *, status: str | None = None, incident_code: str | None = None
) -> list[dict[str, object]]:
    clean_status = optional_choice(status, "status", vocab.COMMAND_POST_STATUSES)
    incident_pk = None
    if incident_code:
        incident_pk = records.record_id(incidents.get_incident(conn, incident_code))
    return records.list_rows(
        conn,
        _POST_SELECT + "WHERE (? IS NULL OR p.status = ?) "
        "AND (? IS NULL OR p.incident_id = ?) ORDER BY p.code",
        (clean_status, clean_status, incident_pk, incident_pk),
        _POST_FIELDS,
    )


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
    clean_role = require_choice(role, "role", vocab.COMMAND_ROLES)
    clean_agency = optional_text(agency, "agency", max_length=120)
    clean_notes = optional_text(notes, "notes")
    if not member_code and not clean_agency:
        raise ValidationError(
            "a command role needs a member or an agency", code="role_holder_required"
        )
    stamp = now_stamp()
    with store.write_transaction():
        post = get_post(store.conn, post_code)
        if post["status"] == "demobilized":
            raise ConflictError(
                f"command post {post['code']} is demobilized", code="command_post_demobilized"
            )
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
                    "the incident commander must be a lead member",
                    code="commander_must_be_lead",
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
        new_id = records.insert(
            store.conn,
            "INSERT INTO command_roles(post_id, role, member_id, agency, assigned_at, "
            "notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (post["id"], clean_role, member_pk, clean_agency, stamp, clean_notes, stamp),
        )
        store.audit(
            actor,
            "assign_role",
            "command_post",
            records.record_id(post),
            {
                "code": post["code"],
                "role": clean_role,
                "member": member_code,
                "agency": clean_agency,
            },
        )
    row = store.conn.execute(_ROLE_SELECT + "WHERE r.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _ROLE_FIELDS)


def relieve_role(store: Store, actor: str, *, post_code: str, role: str) -> dict[str, object]:
    clean_role = require_choice(role, "role", vocab.COMMAND_ROLES)
    stamp = now_stamp()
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
        store.conn.execute(
            "UPDATE command_roles SET relieved_at = ? WHERE id = ?", (stamp, row["id"])
        )
        store.audit(
            actor,
            "relieve_role",
            "command_post",
            records.record_id(post),
            {"code": post["code"], "role": clean_role},
        )
    relieved = store.conn.execute(_ROLE_SELECT + "WHERE r.id = ?", (row["id"],)).fetchone()
    return records.row_dict(relieved, _ROLE_FIELDS)


def list_roles(
    conn: sqlite3.Connection, post_code: str, *, include_relieved: bool = False
) -> list[dict[str, object]]:
    post = get_post(conn, post_code)
    return records.list_rows(
        conn,
        _ROLE_SELECT + "WHERE r.post_id = ? AND (? OR r.relieved_at IS NULL) "
        "ORDER BY r.assigned_at, r.id",
        (post["id"], 1 if include_relieved else 0),
        _ROLE_FIELDS,
    )
