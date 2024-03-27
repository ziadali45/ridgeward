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

from ridgeward import incidents, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_POST_SELECT = (
    "SELECT p.*, i.code AS incident_code FROM command_posts p "
    "JOIN incidents i ON i.id = p.incident_id "
)
_POST_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code incident_code name location status established_at demobilized_at notes"
)
_ROLE_SELECT = (
    "SELECT r.*, p.code AS post_code, m.code AS member_code FROM command_roles r "
    "JOIN command_posts p ON p.id = r.post_id LEFT JOIN members m ON m.id = r.member_id "
)
_ROLE_FIELDS: tuple[str, ...] = records.field_tuple(
    "id post_code role member_code agency assigned_at relieved_at notes"
)

get_post = records.code_getter(
    _POST_SELECT + "WHERE p.code = ?", _POST_FIELDS, "command post", "command_post_not_found"
)


def require_active_post(conn: records.Connection, code: str) -> dict[str, object]:
    """A command post still taking work, or the demobilized refusal.

    Roles, periods, and resource orders all hang off an active
    post; a demobilized one refuses each the same way.
    """
    post = get_post(conn, code)
    if post["status"] == "demobilized":
        raise ConflictError(
            f"command post {post['code']} is demobilized", code="command_post_demobilized"
        )
    return post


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
    clean_code = validation.require_code(code, "command post code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_location = validation.optional_text(location, "location", max_length=200)
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        incident = incidents.require_open_incident(store.conn, incident_code, "command post")
        records.ensure_code_available(
            store.conn,
            "command_posts",
            clean_code,
            label="command post",
            error_code="duplicate_command_post_code",
        )
        store.insert_audited(
            actor,
            "create",
            "command_post",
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
            {"code": clean_code, "incident": incident["code"]},
        )
    return get_post(store.conn, clean_code)


def set_post_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.COMMAND_POST_STATUSES)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        post = get_post(store.conn, code)
        records.require_transition(
            vocab.COMMAND_POST_TRANSITIONS, post, clean_status, "command post"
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


list_posts = listing(
    _POST_SELECT,
    _POST_FIELDS,
    (
        ("status", "p.status", vocab.COMMAND_POST_STATUSES),
        (
            "incident_code",
            "p.incident_id",
            records.id_filter(incidents.get_incident),
        ),
    ),
    search_columns=(),
)
