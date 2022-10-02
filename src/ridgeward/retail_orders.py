"""Retail suppliers and purchase orders.

A purchase order is raised against an active supplier for one
shop, with lines naming a product, an exact quantity, and the
expected unit cost in cents. Receiving may be partial: each
receipt books its units onto the shelf, records what they
actually cost, and the cost variance against expectation is
exact cents, never absorbed. The order's status is earned --
``partial`` once some but not all units have landed,
``received`` only when every line is full -- and over-receiving
a line is refused rather than quietly inflating stock.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.retail_common import clean_name, clean_notes, create_coded, moment, num
from ridgeward.retail_products import get_product
from ridgeward.retail_shops import get_shop
from ridgeward.retail_stock import move_stock
from ridgeward.store import Store
from ridgeward.vocab_retail import (
    MAX_COST_CENTS,
    MAX_LEAD_DAYS,
    MAX_ORDER_QUANTITY,
    ORDER_STATUSES,
    SUPPLIER_STATUSES,
)

_SUPPLIER_SELECT = (
    "SELECT u.*, "
    "(SELECT COUNT(*) FROM retail_purchase_orders o WHERE o.supplier_id = u.id) "
    "AS orders_count, "
    "(SELECT COUNT(*) FROM retail_purchase_orders o WHERE o.supplier_id = u.id "
    "AND o.status != 'received') AS open_orders "
    "FROM retail_suppliers u "
)
_SUPPLIER_FIELDS_TEXT = "id code name contact lead_days status orders_count open_orders notes"
_SUPPLIER_FIELDS: tuple[str, ...] = tuple(_SUPPLIER_FIELDS_TEXT.split())

get_supplier = records.code_getter(
    _SUPPLIER_SELECT + "WHERE u.code = ?",
    _SUPPLIER_FIELDS,
    "retail supplier",
    "supplier_not_found",
)

_ORDER_SELECT = (
    "SELECT o.*, u.code AS supplier_code, s.code AS shop_code, "
    "(SELECT COUNT(*) FROM retail_po_lines l WHERE l.order_id = o.id) AS line_count, "
    "(SELECT COALESCE(SUM(l.quantity_ordered), 0) FROM retail_po_lines l "
    "WHERE l.order_id = o.id) AS units_ordered, "
    "(SELECT COALESCE(SUM(l.quantity_received), 0) FROM retail_po_lines l "
    "WHERE l.order_id = o.id) AS units_received, "
    "(SELECT COALESCE(SUM(l.quantity_ordered * l.unit_cost_cents), 0) "
    "FROM retail_po_lines l WHERE l.order_id = o.id) AS expected_cost_cents, "
    "(SELECT COALESCE(SUM(l.received_cost_cents), 0) FROM retail_po_lines l "
    "WHERE l.order_id = o.id) AS received_cost_cents, "
    "(SELECT COALESCE(SUM(l.quantity_received * l.unit_cost_cents), 0) "
    "FROM retail_po_lines l WHERE l.order_id = o.id) AS expected_received_cents "
    "FROM retail_purchase_orders o "
    "JOIN retail_suppliers u ON u.id = o.supplier_id "
    "JOIN retail_shops s ON s.id = o.shop_id "
)
_ORDER_FIELDS_TEXT = (
    "id code supplier_code shop_code status expected_on line_count "
    "units_ordered units_received expected_cost_cents received_cost_cents "
    "expected_received_cents notes"
)
_ORDER_FIELDS: tuple[str, ...] = tuple(_ORDER_FIELDS_TEXT.split())
_PO_LINE_FIELDS_TEXT = (
    "id order_code product_code quantity_ordered quantity_received "
    "unit_cost_cents received_cost_cents"
)
_PO_LINE_FIELDS: tuple[str, ...] = tuple(_PO_LINE_FIELDS_TEXT.split())


def _order_dict(row: sqlite3.Row) -> dict[str, object]:
    order = records.row_dict(row, _ORDER_FIELDS)
    order["units_outstanding"] = num(order, "units_ordered") - num(order, "units_received")
    order["cost_variance_cents"] = num(order, "received_cost_cents") - num(
        order, "expected_received_cents"
    )
    expected_on = order["expected_on"]
    order["overdue"] = bool(
        expected_on
        and order["status"] != "received"
        and str(expected_on) < timeutil.format_date(timeutil.today_utc())
    )
    return order


def get_order(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _ORDER_SELECT + "WHERE o.code = ?", code, "purchase order", "order_not_found"
    )
    return _order_dict(row)


def order_lines(conn: sqlite3.Connection, order_pk: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT l.*, o.code AS order_code, p.code AS product_code "
        "FROM retail_po_lines l JOIN retail_purchase_orders o ON o.id = l.order_id "
        "JOIN retail_products p ON p.id = l.product_id WHERE l.order_id = ? ORDER BY l.id",
        (order_pk,),
    ).fetchall()
    lines = []
    for row in rows:
        line = records.row_dict(row, _PO_LINE_FIELDS)
        line["units_outstanding"] = num(line, "quantity_ordered") - num(line, "quantity_received")
        line["expected_cost_cents"] = num(line, "quantity_ordered") * num(line, "unit_cost_cents")
        line["cost_variance_cents"] = num(line, "received_cost_cents") - num(
            line, "quantity_received"
        ) * num(line, "unit_cost_cents")
        lines.append(line)
    return lines


def create_supplier(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    contact: str = "",
    lead_days: int = 7,
    status: str = "active",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "supplier code")
    with store.write_transaction():
        create_coded(
            store,
            actor,
            table="retail_suppliers",
            entity="retail_supplier",
            label="retail supplier",
            duplicate_code="duplicate_supplier_code",
            code=clean_code,
            sql=(
                "INSERT INTO retail_suppliers(code, name, contact, lead_days, status, "
                "notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                clean_name(name),
                validation.optional_text(contact, "contact", max_length=200),
                validation.require_int(lead_days, "lead_days", minimum=0, maximum=MAX_LEAD_DAYS),
                validation.require_choice(status, "status", SUPPLIER_STATUSES),
                clean_notes(notes),
            ),
        )
    return get_supplier(store.conn, clean_code)


def create_order(
    store: Store,
    actor: str,
    *,
    code: str,
    supplier_code: str,
    shop_code: str,
    expected_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "purchase order code")
    expected = (
        timeutil.format_date(timeutil.parse_date(expected_on, "expected_on"))
        if expected_on
        else None
    )
    with store.write_transaction():
        supplier = get_supplier(store.conn, supplier_code)
        if supplier["status"] != "active":
            raise ConflictError(
                f"supplier {supplier['code']} is inactive and takes no orders",
                code="supplier_inactive",
            )
        shop = get_shop(store.conn, shop_code)
        create_coded(
            store,
            actor,
            table="retail_purchase_orders",
            entity="retail_purchase_order",
            label="purchase order",
            duplicate_code="duplicate_order_code",
            code=clean_code,
            sql=(
                "INSERT INTO retail_purchase_orders(code, supplier_id, shop_id, status, "
                "expected_on, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, 'open', ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(supplier),
                records.record_id(shop),
                expected,
                clean_notes(notes),
            ),
        )
    return get_order(store.conn, clean_code)


def list_orders(
    conn: sqlite3.Connection,
    *,
    shop_code: str | None = None,
    supplier_code: str | None = None,
    status: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    shop_pk = records.record_id(get_shop(conn, shop_code)) if shop_code else None
    supplier_pk = records.record_id(get_supplier(conn, supplier_code)) if supplier_code else None
    rows = conn.execute(
        _ORDER_SELECT + "WHERE (? IS NULL OR o.shop_id = ?) "
        "AND (? IS NULL OR o.supplier_id = ?) AND (? IS NULL OR o.status = ?) "
        "AND (? IS NULL OR o.code LIKE ? ESCAPE '\\') ORDER BY o.code",
        (
            shop_pk,
            shop_pk,
            supplier_pk,
            supplier_pk,
            validation.optional_choice(status, "status", ORDER_STATUSES),
            validation.optional_choice(status, "status", ORDER_STATUSES),
            validation.search_pattern(search),
            validation.search_pattern(search),
        ),
    ).fetchall()
    return [_order_dict(row) for row in rows]


def add_order_line(
    store: Store,
    actor: str,
    *,
    order_code: str,
    product_code: str,
    quantity: int,
    unit_cost_cents: int,
) -> dict[str, object]:
    """Add a line to an open order at its expected unit cost.

    The same product again at the same expected cost grows the
    line; at a different cost it is refused, because receipts
    name a product and must know which expectation they vary
    against. Once receiving starts the order is partial and its
    lines are fixed history.
    """
    clean_quantity = validation.require_int(
        quantity, "quantity", minimum=1, maximum=MAX_ORDER_QUANTITY
    )
    clean_cost = validation.require_int(
        unit_cost_cents, "unit_cost_cents", minimum=0, maximum=MAX_COST_CENTS
    )
    with store.write_transaction():
        order = get_order(store.conn, order_code)
        if order["status"] != "open":
            raise ConflictError(
                f"purchase order {order['code']} is {order['status']} and takes no new lines",
                code="order_not_open",
            )
        product = get_product(store.conn, product_code)
        if product["shop_code"] != order["shop_code"]:
            raise ConflictError(
                f"product {product['code']} belongs to {product['shop_code']}, "
                f"order {order['code']} is for {order['shop_code']}",
                code="product_wrong_shop",
            )
        if product["status"] != "active":
            raise ConflictError(
                f"product {product['code']} is discontinued and cannot be ordered",
                code="product_discontinued",
            )
        existing = store.conn.execute(
            "SELECT id, quantity_ordered, unit_cost_cents FROM retail_po_lines "
            "WHERE order_id = ? AND product_id = ?",
            (order["id"], product["id"]),
        ).fetchone()
        if existing is not None and int(existing["unit_cost_cents"]) != clean_cost:
            raise ConflictError(
                f"order {order['code']} already expects {product['code']} at "
                f"{existing['unit_cost_cents']} cents, not {clean_cost}",
                code="po_line_cost_conflict",
            )
        if existing is not None:
            merged = int(existing["quantity_ordered"]) + clean_quantity
            if merged > MAX_ORDER_QUANTITY:
                raise ConflictError(
                    f"ordered quantity {merged} exceeds {MAX_ORDER_QUANTITY}",
                    code="line_quantity_exceeded",
                )
            store.conn.execute(
                "UPDATE retail_po_lines SET quantity_ordered = ?, updated_at = ? WHERE id = ?",
                (merged, timeutil.now_stamp(), existing["id"]),
            )
            store.audit(
                actor,
                "update",
                "retail_po_line",
                int(existing["id"]),
                {"order": order["code"], "product": product["code"], "quantity": merged},
            )
        else:
            store.insert_audited(
                actor,
                "create",
                "retail_po_line",
                "INSERT INTO retail_po_lines(order_id, product_id, quantity_ordered, "
                "unit_cost_cents, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    order["id"],
                    product["id"],
                    clean_quantity,
                    clean_cost,
                    timeutil.now_stamp(),
                    timeutil.now_stamp(),
                ),
                {"order": order["code"], "product": product["code"], "quantity": clean_quantity},
            )
        fresh = get_order(store.conn, order_code)
        fresh["lines"] = order_lines(store.conn, records.record_id(fresh))
    return fresh


def receive_order(
    store: Store,
    actor: str,
    code: str,
    *,
    product_code: str,
    quantity: int,
    actual_unit_cost_cents: int | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Receive units against one line, in part or in full.

    Stock, the line's received count and actual cost, and the
    order's earned status land in one transaction. The receipt
    reports its own cost variance: actual less expected for
    exactly the units that arrived.
    """
    clean_quantity = validation.require_int(
        quantity, "quantity", minimum=1, maximum=MAX_ORDER_QUANTITY
    )
    actual_cost = (
        validation.require_int(
            actual_unit_cost_cents,
            "actual_unit_cost_cents",
            minimum=0,
            maximum=MAX_COST_CENTS,
        )
        if actual_unit_cost_cents is not None
        else None
    )
    occurred = moment(at, "at")
    with store.write_transaction():
        order = get_order(store.conn, code)
        if order["status"] == "received":
            raise ConflictError(
                f"purchase order {order['code']} is fully received",
                code="order_received",
            )
        product = get_product(store.conn, product_code)
        line_row = store.conn.execute(
            "SELECT * FROM retail_po_lines WHERE order_id = ? AND product_id = ?",
            (order["id"], product["id"]),
        ).fetchone()
        if line_row is None:
            raise ConflictError(
                f"purchase order {order['code']} has no line for {product['code']}",
                code="po_line_not_found",
            )
        outstanding = int(line_row["quantity_ordered"]) - int(line_row["quantity_received"])
        if clean_quantity > outstanding:
            raise ConflictError(
                f"order {order['code']} awaits {outstanding} of {product['code']}, "
                f"cannot receive {clean_quantity}",
                code="receive_exceeds_ordered",
            )
        unit_cost = int(line_row["unit_cost_cents"]) if actual_cost is None else actual_cost
        variance = clean_quantity * (unit_cost - int(line_row["unit_cost_cents"]))
        move_stock(
            store,
            actor,
            product,
            kind="po_receive",
            delta_units=clean_quantity,
            ref_code=str(order["code"]),
            occurred_text=timeutil.format_datetime(occurred),
        )
        store.conn.execute(
            "UPDATE retail_po_lines SET quantity_received = quantity_received + ?, "
            "received_cost_cents = received_cost_cents + ?, updated_at = ? WHERE id = ?",
            (clean_quantity, clean_quantity * unit_cost, timeutil.now_stamp(), line_row["id"]),
        )
        fresh = get_order(store.conn, code)
        earned = "received" if num(fresh, "units_outstanding") == 0 else "partial"
        store.conn.execute(
            "UPDATE retail_purchase_orders SET status = ?, updated_at = ? WHERE id = ?",
            (earned, timeutil.now_stamp(), order["id"]),
        )
        store.audit(
            actor,
            "receive",
            "retail_purchase_order",
            records.record_id(order),
            {
                "code": order["code"],
                "product": product["code"],
                "quantity": clean_quantity,
                "cost_variance_cents": variance,
                "status": earned,
            },
        )
        fresh = get_order(store.conn, code)
        fresh["lines"] = order_lines(store.conn, records.record_id(fresh))
    fresh["received_product"] = product["code"]
    fresh["received_quantity"] = clean_quantity
    fresh["receipt_cost_cents"] = clean_quantity * unit_cost
    fresh["receipt_variance_cents"] = variance
    fresh["stock_units"] = get_product(store.conn, product_code)["stock_units"]
    return fresh
