"""Resource orders against a command post, and the command summary.

Orders move requested -> approved -> ordered -> filled, with
cancellation from any open state; filled and cancelled are terminal.
A command post cannot demobilize while orders are still open, so an
unfilled need is never lost in the paperwork.
"""

from __future__ import annotations

import sqlite3

from ridgeward import command, records, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_stamp, now_utc, parse_datetime
from ridgeward.validation import (
    optional_choice,
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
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


def get_order(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        _ORDER_SELECT + "WHERE o.code = ?",
        code,
        "resource order",
        "resource_order_not_found",
    )
    return records.row_dict(row, _ORDER_FIELDS)


def create_order(
    store: Store,
    actor: str,
    *,
    code: str,
    post_code: str,
    kind: str,
    description: str,
    quantity: int = 1,
    priority: str = "normal",
    needed_by: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "resource order code")
    clean_kind = require_choice(kind, "kind", vocab.RESOURCE_KINDS)
    clean_description = require_text(description, "description", max_length=300)
    clean_quantity = require_int(quantity, "quantity", minimum=1, maximum=10000)
    clean_priority = require_choice(priority, "priority", vocab.OBJECTIVE_PRIORITIES)
    clean_needed = None
    if needed_by:
        needed = parse_datetime(needed_by, "needed_by")
        if needed < now_utc():
            raise ValidationError("needed_by must not be in the past", code="date_in_past")
        clean_needed = format_datetime(needed)
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        post = command.get_post(store.conn, post_code)
        if post["status"] == "demobilized":
            raise ConflictError(
                f"command post {post['code']} is demobilized",
                code="command_post_demobilized",
            )
        records.ensure_code_available(
            store.conn,
            "resource_orders",
            clean_code,
            label="resource order",
            error_code="duplicate_resource_order_code",
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO resource_orders(code, post_id, kind, description, quantity, "
            "priority, status, needed_by, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'requested', ?, ?, ?, ?)",
            (
                clean_code,
                post["id"],
                clean_kind,
                clean_description,
                clean_quantity,
                clean_priority,
                clean_needed,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(
            actor,
            "create",
            "resource_order",
            new_id,
            {"code": clean_code, "post": post["code"], "kind": clean_kind},
        )
    return get_order(store.conn, clean_code)


def advance_order(store: Store, actor: str, *, code: str, status: str) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.RESOURCE_ORDER_STATUSES)
    stamp = now_stamp()
    with store.write_transaction():
        order = get_order(store.conn, code)
        records.require_transition(
            vocab.RESOURCE_ORDER_TRANSITIONS,
            str(order["status"]),
            clean_status,
            "resource order",
            str(order["code"]),
        )
        if clean_status == "filled":
            store.conn.execute(
                "UPDATE resource_orders SET status = ?, filled_at = ?, updated_at = ? WHERE id = ?",
                (clean_status, stamp, stamp, order["id"]),
            )
        else:
            store.conn.execute(
                "UPDATE resource_orders SET status = ?, updated_at = ? WHERE id = ?",
                (clean_status, stamp, order["id"]),
            )
        store.audit(
            actor,
            "status",
            "resource_order",
            records.record_id(order),
            {"code": order["code"], "from": order["status"], "to": clean_status},
        )
    return get_order(store.conn, code)


def list_orders(
    conn: sqlite3.Connection,
    *,
    post_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> list[dict[str, object]]:
    clean_status = optional_choice(status, "status", vocab.RESOURCE_ORDER_STATUSES)
    clean_kind = optional_choice(kind, "kind", vocab.RESOURCE_KINDS)
    post_pk = records.record_id(command.get_post(conn, post_code)) if post_code else None
    return records.list_rows(
        conn,
        _ORDER_SELECT + "WHERE (? IS NULL OR o.post_id = ?) "
        "AND (? IS NULL OR o.status = ?) AND (? IS NULL OR o.kind = ?) "
        "ORDER BY o.needed_by IS NULL, o.needed_by, o.code",
        (post_pk, post_pk, clean_status, clean_status, clean_kind, clean_kind),
        _ORDER_FIELDS,
    )


def command_summary(conn: sqlite3.Connection) -> dict[str, object]:
    """Active posts, unfilled orders by priority, and open objectives."""
    posts = conn.execute(
        "SELECT status, COUNT(*) AS n FROM command_posts GROUP BY status"
    ).fetchall()
    orders = conn.execute(
        "SELECT priority, COUNT(*) AS n FROM resource_orders "
        "WHERE status IN ('requested', 'approved', 'ordered') GROUP BY priority"
    ).fetchall()
    objectives = conn.execute(
        "SELECT COUNT(*) AS n FROM period_objectives WHERE status = 'open'"
    ).fetchone()
    unfilled_roles = conn.execute(
        "SELECT p.code AS post_code, COUNT(r.id) AS filled FROM command_posts p "
        "LEFT JOIN command_roles r ON r.post_id = p.id AND r.relieved_at IS NULL "
        "WHERE p.status = 'active' GROUP BY p.id ORDER BY p.code"
    ).fetchall()
    return {
        "posts_by_status": {row["status"]: row["n"] for row in posts},
        "open_orders_by_priority": {row["priority"]: row["n"] for row in orders},
        "open_objectives": int(objectives["n"]),
        "active_post_roles_filled": {
            row["post_code"]: int(row["filled"]) for row in unfilled_roles
        },
    }
