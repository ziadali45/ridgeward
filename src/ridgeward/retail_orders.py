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

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.retail_common import refuse
from ridgeward.retail_shops import get_shop
from ridgeward.store import Store
from ridgeward.vocab_retail import (
    MAX_LEAD_DAYS,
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
    _SUPPLIER_SELECT + "WHERE u.code = ?", _SUPPLIER_FIELDS, "retail supplier", "supplier_not_found"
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


def _order_dict(row: records.Row) -> dict[str, object]:
    order = records.row_dict(row, _ORDER_FIELDS)
    order["units_outstanding"] = dc.num(order, "units_ordered") - dc.num(order, "units_received")
    order["cost_variance_cents"] = dc.num(order, "received_cost_cents") - dc.num(
        order, "expected_received_cents"
    )
    expected_on = order["expected_on"]
    order["overdue"] = bool(
        expected_on
        and order["status"] != "received"
        and str(expected_on) < timeutil.format_date(timeutil.today_utc())
    )
    return order


def get_order(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _ORDER_SELECT + "WHERE o.code = ?", code, "purchase order", "order_not_found"
    )
    return _order_dict(row)


def order_lines(conn: records.Connection, order_pk: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT l.*, o.code AS order_code, p.code AS product_code "
        "FROM retail_po_lines l JOIN retail_purchase_orders o ON o.id = l.order_id "
        "JOIN retail_products p ON p.id = l.product_id WHERE l.order_id = ? ORDER BY l.id",
        (order_pk,),
    ).fetchall()
    lines = []
    for row in rows:
        line = records.row_dict(row, _PO_LINE_FIELDS)
        line["units_outstanding"] = dc.num(line, "quantity_ordered") - dc.num(
            line, "quantity_received"
        )
        line["expected_cost_cents"] = dc.num(line, "quantity_ordered") * dc.num(
            line, "unit_cost_cents"
        )
        line["cost_variance_cents"] = dc.num(line, "received_cost_cents") - dc.num(
            line, "quantity_received"
        ) * dc.num(line, "unit_cost_cents")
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
        dc.create_coded(
            store,
            actor,
            "retail_suppliers",
            "retail_supplier",
            "retail supplier",
            "duplicate_supplier_code",
            clean_code,
            columns="code name contact lead_days status notes",
            values=(
                clean_code,
                dc.clean_name(name),
                validation.optional_text(contact, "contact", max_length=200),
                validation.require_int(lead_days, "lead_days", minimum=0, maximum=MAX_LEAD_DAYS),
                validation.require_choice(status, "status", SUPPLIER_STATUSES),
                dc.clean_notes(notes),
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
            refuse(
                f"supplier {supplier['code']} is inactive and takes no orders", "supplier_inactive"
            )
        shop = get_shop(store.conn, shop_code)
        dc.create_coded(
            store,
            actor,
            "retail_purchase_orders",
            "retail_purchase_order",
            "purchase order",
            "duplicate_order_code",
            clean_code,
            columns="code supplier_id shop_id status expected_on notes",
            literals={"status": "open"},
            values=(
                clean_code,
                records.record_id(supplier),
                records.record_id(shop),
                expected,
                dc.clean_notes(notes),
            ),
        )
    return get_order(store.conn, clean_code)


def list_orders(
    conn: records.Connection,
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
