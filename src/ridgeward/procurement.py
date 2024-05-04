"""Purchase orders and receiving for patrol equipment.

An order is drafted with priced lines, sent to the vendor, then received
against line by line. Receiving more than a line ordered is refused, an
order that has taken any delivery cannot be cancelled, and a receipt
carrying serial numbers registers one capital asset per serial in the
same transaction, so stock and the asset register can never disagree.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_ORDER_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code vendor ordered_on expected_on status sent_on cancelled_on notes"
)
_LINE_FIELDS: tuple[str, ...] = records.field_tuple(
    "id line_number description kind quantity unit_cost_cents "
    "received_quantity outstanding_quantity line_total_cents received_cents"
)
_LINE_SELECT = (
    "SELECT l.*, ROW_NUMBER() OVER (ORDER BY l.id) AS line_number, "
    "l.quantity - l.received_quantity AS outstanding_quantity, "
    "l.quantity * l.unit_cost_cents AS line_total_cents, "
    "l.received_quantity * l.unit_cost_cents AS received_cents "
    "FROM purchase_order_lines l WHERE l.order_id = ? ORDER BY l.id"
)


def _order_lines(conn: records.Connection, order_id: int) -> list[dict[str, object]]:
    return records.list_rows(conn, _LINE_SELECT, (order_id,), _LINE_FIELDS)


def _enrich_order(order: dict[str, object], lines: list[dict[str, object]]) -> dict[str, object]:
    order["lines"] = lines
    order["ordered_cents"] = sum(int(str(line["line_total_cents"])) for line in lines)
    order["received_cents"] = sum(int(str(line["received_cents"])) for line in lines)
    order["outstanding_cents"] = int(str(order["ordered_cents"])) - int(
        str(order["received_cents"])
    )
    order["overdue"] = bool(
        order["status"] in ("sent", "partially_received")
        and order["expected_on"]
        and str(order["expected_on"]) < timeutil.format_date(timeutil.today_utc())
    )
    return order


def get_order(conn: records.Connection, code: str) -> dict[str, object]:
    order = records.code_getter(
        "SELECT * FROM purchase_orders WHERE code = ?",
        _ORDER_FIELDS,
        "purchase order",
        "purchase_order_not_found",
    )(conn, code)
    return _enrich_order(order, _order_lines(conn, records.record_id(order)))


def create_order(
    store: Store,
    actor: str,
    *,
    code: str,
    vendor: str,
    ordered_on: str | None = None,
    expected_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "purchase order code")
    clean_vendor = validation.require_text(vendor, "vendor", max_length=160)
    ordered = timeutil.parse_date(ordered_on, "ordered_on") if ordered_on else timeutil.today_utc()
    if ordered > timeutil.today_utc():
        raise ValidationError("ordered_on must not be in the future", code="date_in_future")
    expected = timeutil.parse_date(expected_on, "expected_on") if expected_on else None
    if expected is not None and expected < ordered:
        raise ValidationError(
            f"expected_on {timeutil.format_date(expected)} is before "
            f"ordered_on {timeutil.format_date(ordered)}",
            code="date_before_order",
        )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "purchase_orders", clean_code, "purchase order", "duplicate_order_code"
        )
        store.insert_audited(
            actor,
            "create",
            "purchase_order",
            "INSERT INTO purchase_orders(code, vendor, ordered_on, expected_on, status, "
            "notes, created_at, updated_at) VALUES (?, ?, ?, ?, 'draft', ?, ?, ?)",
            (
                clean_code,
                clean_vendor,
                timeutil.format_date(ordered),
                timeutil.format_date(expected) if expected else None,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "vendor": clean_vendor},
        )
    return get_order(store.conn, clean_code)


def add_line(
    store: Store,
    actor: str,
    *,
    order_code: str,
    description: str,
    kind: str,
    quantity: int,
    unit_cost_cents: int,
) -> dict[str, object]:
    clean_description = validation.require_text(description, "description", max_length=300)
    clean_kind = validation.require_choice(kind, "kind", vocab.EQUIPMENT_KINDS)
    clean_quantity = validation.require_int(quantity, "quantity", minimum=1, maximum=100_000)
    clean_cost = validation.require_int(
        unit_cost_cents, "unit_cost_cents", minimum=1, maximum=vocab.MAX_ASSET_COST_CENTS
    )
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        order = get_order(store.conn, order_code)
        if order["status"] != "draft":
            raise ConflictError(
                f"purchase order {order['code']} is {order['status']}; lines only change in draft",
                code="order_not_draft",
            )
        store.insert_audited(
            actor,
            "order_line",
            "purchase_order",
            "INSERT INTO purchase_order_lines(order_id, description, kind, quantity, "
            "unit_cost_cents, received_quantity, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
            (
                order["id"],
                clean_description,
                clean_kind,
                clean_quantity,
                clean_cost,
                stamp,
                stamp,
            ),
            {
                "code": order["code"],
                "quantity": clean_quantity,
                "unit_cost_cents": clean_cost,
            },
        )
    return get_order(store.conn, order_code)
