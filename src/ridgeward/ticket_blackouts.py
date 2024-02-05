"""Pass product blackout dates.

Blackouts are per product: a scan on a blackout date is refused
even when the pass is otherwise valid. The product register
itself lives in ticket_products."""

from __future__ import annotations

from datetime import date

from ridgeward import records, snowmaking_common, timeutil, validation
from ridgeward.errors import DuplicateError, NotFoundError
from ridgeward.store import Store
from ridgeward.ticket_products import get_product, require_sellable

_BLACKOUT_SELECT = (
    "SELECT b.*, p.code AS product_code FROM ticket_blackouts b "
    "JOIN ticket_products p ON p.id = b.product_id "
)

_BLACKOUT_FIELDS_TEXT = "id product_code blackout_on reason notes"

_BLACKOUT_FIELDS: tuple[str, ...] = tuple(_BLACKOUT_FIELDS_TEXT.split())


def _blackout_row(conn: records.Connection, product_pk: int, on: date) -> records.Row | None:
    row: records.Row | None = conn.execute(
        _BLACKOUT_SELECT + "WHERE b.product_id = ? AND b.blackout_on = ?",
        (product_pk, timeutil.format_date(on)),
    ).fetchone()
    return row


def is_blackout(conn: records.Connection, product_pk: int, on: date) -> bool:
    """Whether a product refuses scans on one date."""
    return _blackout_row(conn, product_pk, on) is not None


def add_blackout(
    store: Store,
    actor: str,
    *,
    product_code: str,
    blackout_on: str,
    reason: str,
    notes: str = "",
) -> dict[str, object]:
    on = timeutil.parse_date(blackout_on, "blackout_on")
    clean_reason = validation.require_text(reason, "reason", max_length=200)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        product = get_product(store.conn, product_code)
        require_sellable(product)
        product_pk = records.record_id(product)
        if _blackout_row(store.conn, product_pk, on) is not None:
            raise DuplicateError(
                f"{product['code']} already blacks out {timeutil.format_date(on)}",
                code="duplicate_blackout_date",
            )
        new_id = store.insert_audited(
            actor,
            "create",
            "ticket_blackout",
            "INSERT INTO ticket_blackouts(product_id, blackout_on, reason, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                product_pk,
                timeutil.format_date(on),
                clean_reason,
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"product": product["code"], "blackout_on": timeutil.format_date(on)},
        )
        row = store.conn.execute(_BLACKOUT_SELECT + "WHERE b.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _BLACKOUT_FIELDS)


def list_blackouts(
    conn: records.Connection,
    *,
    product_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    start, end = snowmaking_common.date_range(from_on, to_on)
    product_pk = records.record_id(get_product(conn, product_code)) if product_code else None
    rows = conn.execute(
        _BLACKOUT_SELECT + "WHERE (? IS NULL OR b.product_id = ?) "
        "AND (? IS NULL OR b.blackout_on >= ?) AND (? IS NULL OR b.blackout_on <= ?) "
        "ORDER BY b.blackout_on, p.code",
        (
            product_pk,
            product_pk,
            timeutil.format_date(start) if start else None,
            timeutil.format_date(start) if start else None,
            timeutil.format_date(end) if end else None,
            timeutil.format_date(end) if end else None,
        ),
    ).fetchall()
    return [records.row_dict(row, _BLACKOUT_FIELDS) for row in rows]


def remove_blackout(
    store: Store, actor: str, *, product_code: str, blackout_on: str
) -> dict[str, object]:
    on = timeutil.parse_date(blackout_on, "blackout_on")
    with store.write_transaction():
        product = get_product(store.conn, product_code)
        row = _blackout_row(store.conn, records.record_id(product), on)
        if row is None:
            raise NotFoundError(
                f"{product['code']} has no blackout on {timeutil.format_date(on)}",
                code="blackout_not_found",
            )
        removed = records.row_dict(row, _BLACKOUT_FIELDS)
        store.execute_audited(
            actor,
            "remove",
            "ticket_blackout",
            records.record_id(removed),
            "DELETE FROM ticket_blackouts WHERE id = ?",
            (removed["id"],),
            {"product": product["code"], "blackout_on": timeutil.format_date(on)},
        )
    removed["removed"] = True
    return removed
