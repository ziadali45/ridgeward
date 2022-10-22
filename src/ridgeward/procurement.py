"""Purchase orders and receiving for patrol equipment.

An order is drafted with priced lines, sent to the vendor, then received
against line by line. Receiving more than a line ordered is refused, an
order that has taken any delivery cannot be cancelled, and a receipt
carrying serial numbers registers one capital asset per serial in the
same transaction, so stock and the asset register can never disagree.
"""

from __future__ import annotations

import json
import sqlite3

from ridgeward import assets, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.store import Store

_ORDER_FIELDS_TEXT = "id code vendor ordered_on expected_on status sent_on cancelled_on notes"
_ORDER_FIELDS: tuple[str, ...] = tuple(_ORDER_FIELDS_TEXT.split())
_LINE_FIELDS_TEXT = (
    "id line_number description kind quantity unit_cost_cents "
    "received_quantity outstanding_quantity line_total_cents received_cents"
)
_LINE_FIELDS: tuple[str, ...] = tuple(_LINE_FIELDS_TEXT.split())
_LINE_SELECT = (
    "SELECT l.*, ROW_NUMBER() OVER (ORDER BY l.id) AS line_number, "
    "l.quantity - l.received_quantity AS outstanding_quantity, "
    "l.quantity * l.unit_cost_cents AS line_total_cents, "
    "l.received_quantity * l.unit_cost_cents AS received_cents "
    "FROM purchase_order_lines l WHERE l.order_id = ? ORDER BY l.id"
)


def _order_lines(conn: sqlite3.Connection, order_id: int) -> list[dict[str, object]]:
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


def get_order(conn: sqlite3.Connection, code: str) -> dict[str, object]:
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


def list_orders(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    vendor: str | None = None,
    overdue_only: bool = False,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.PURCHASE_ORDER_STATUSES)
    pattern = validation.search_pattern(vendor)
    today = timeutil.format_date(timeutil.today_utc())
    rows = records.list_rows(
        conn,
        "SELECT * FROM purchase_orders WHERE (? IS NULL OR status = ?) "
        "AND (? IS NULL OR vendor LIKE ? ESCAPE '\\') "
        "AND (? = 0 OR (status IN ('sent', 'partially_received') "
        "AND expected_on IS NOT NULL AND expected_on < ?)) "
        "ORDER BY ordered_on, code",
        (clean_status, clean_status, pattern, pattern, 1 if overdue_only else 0, today),
        _ORDER_FIELDS,
    )
    if not rows:
        return []
    # One batched line query for the whole page, grouped in Python;
    # listing orders must not degrade into a query per order.
    ids = [records.record_id(row) for row in rows]
    line_rows = conn.execute(
        "SELECT l.*, ROW_NUMBER() OVER (PARTITION BY l.order_id ORDER BY l.id) "
        "AS line_number, l.quantity - l.received_quantity AS outstanding_quantity, "
        "l.quantity * l.unit_cost_cents AS line_total_cents, "
        "l.received_quantity * l.unit_cost_cents AS received_cents "
        "FROM purchase_order_lines l "
        "WHERE l.order_id IN (SELECT value FROM json_each(?)) "
        "ORDER BY l.order_id, l.id",
        (json.dumps(ids),),
    ).fetchall()
    grouped: dict[int, list[dict[str, object]]] = {order_id: [] for order_id in ids}
    for line_row in line_rows:
        grouped[int(line_row["order_id"])].append(records.row_dict(line_row, _LINE_FIELDS))
    return [_enrich_order(row, grouped[records.record_id(row)]) for row in rows]


def advance_order(
    store: Store, actor: str, code: str, *, status: str, on: str | None = None
) -> dict[str, object]:
    target = validation.require_choice(status, "status", vocab.PURCHASE_ORDER_STATUSES)
    when = timeutil.parse_date(on, "on") if on else timeutil.today_utc()
    if when > timeutil.today_utc():
        raise ValidationError("on must not be in the future", code="date_in_future")
    with store.write_transaction():
        order = get_order(store.conn, code)
        if target not in ("sent", "cancelled"):
            raise ValidationError(
                f"purchase order status {target} is derived from receiving, not set directly",
                code="order_status_derived",
            )
        records.require_transition(
            vocab.PURCHASE_ORDER_TRANSITIONS, str(order["status"]), target, "purchase order", code
        )
        if when < timeutil.parse_stored_date(str(order["ordered_on"])):
            raise ValidationError(
                f"on {timeutil.format_date(when)} is before ordered_on {order['ordered_on']}",
                code="date_before_order",
            )
        lines = records.dict_list(order["lines"], "order lines")
        if target == "sent" and not lines:
            raise ValidationError(
                f"purchase order {order['code']} has no lines to send", code="order_empty"
            )
        received = sum(int(str(line["received_quantity"])) for line in lines)
        if target == "cancelled" and received:
            raise ConflictError(
                f"purchase order {order['code']} already received {received} unit(s) "
                "and cannot be cancelled",
                code="order_already_received",
            )
        column = "sent_on" if target == "sent" else "cancelled_on"
        store.conn.execute(
            f"UPDATE purchase_orders SET status = ?, {column} = ?, updated_at = ? WHERE id = ?",
            (target, timeutil.format_date(when), timeutil.now_stamp(), order["id"]),
        )
        store.audit(
            actor,
            "order_advance",
            "purchase_order",
            records.record_id(order),
            {"code": order["code"], "from": order["status"], "to": target},
        )
    return get_order(store.conn, code)


def _next_asset_code(conn: sqlite3.Connection, prefix: str) -> str:
    """First free ``PREFIX-NNN`` asset code, from one bounded query.

    Existing suffixes are read once; the first gap (or one past the
    largest) is the answer, so allocation is O(existing) with no
    probe-per-candidate loop.
    """
    rows = conn.execute(
        "SELECT code FROM assets WHERE code LIKE ? ESCAPE '\\'",
        (validation.escape_like(prefix) + "-%",),
    ).fetchall()
    taken: set[int] = set()
    for row in rows:
        suffix = str(row["code"]).rsplit("-", 1)[-1]
        if suffix.isdigit():
            taken.add(int(suffix))
    number = 1
    while number in taken:
        number += 1
    return validation.require_code(f"{prefix}-{number:03d}", "asset code")


def receive_line(
    store: Store,
    actor: str,
    *,
    order_code: str,
    line_number: int,
    quantity: int,
    received_on: str | None = None,
    serial_numbers: tuple[str, ...] = (),
    asset_prefix: str | None = None,
    manufacturer: str | None = None,
    model: str = "",
    zone_code: str | None = None,
    salvage_cents: int = 0,
    useful_life_months: int = 60,
    depreciation_method: str = "straight_line",
    warranty_months: int = 12,
) -> dict[str, object]:
    clean_line = validation.require_int(line_number, "line", minimum=1, maximum=100_000)
    clean_quantity = validation.require_int(quantity, "quantity", minimum=1, maximum=100_000)
    received = (
        timeutil.parse_date(received_on, "received_on") if received_on else timeutil.today_utc()
    )
    if received > timeutil.today_utc():
        raise ValidationError("received_on must not be in the future", code="date_in_future")
    serials = tuple(
        validation.require_text(serial, "serial_number", max_length=64) for serial in serial_numbers
    )
    if serials and len(serials) != clean_quantity:
        raise ValidationError(
            f"received {clean_quantity} unit(s) but {len(serials)} serial number(s) given; "
            "registering assets needs exactly one serial per unit",
            code="serial_count_mismatch",
        )
    if len({serial.upper() for serial in serials}) != len(serials):
        raise ValidationError(
            "serial numbers in one receipt must be distinct", code="duplicate_serial_number"
        )
    prefix = validation.require_code(asset_prefix, "asset_prefix") if asset_prefix else None
    if serials and prefix is None:
        raise ValidationError(
            "asset_prefix is required when serial numbers register assets", code="missing_field"
        )
    created_codes: list[str] = []
    with store.write_transaction():
        order = get_order(store.conn, order_code)
        if order["status"] not in ("sent", "partially_received"):
            raise ConflictError(
                f"purchase order {order['code']} is {order['status']} and takes no receipts",
                code="order_not_receivable",
            )
        if received < timeutil.parse_stored_date(str(order["ordered_on"])):
            raise ValidationError(
                f"received_on {timeutil.format_date(received)} is before "
                f"ordered_on {order['ordered_on']}",
                code="date_before_order",
            )
        lines = records.dict_list(order["lines"], "order lines")
        if clean_line > len(lines):
            raise NotFoundError(
                f"purchase order {order['code']} has no line {clean_line}",
                code="order_line_not_found",
            )
        line = lines[clean_line - 1]
        outstanding = int(str(line["outstanding_quantity"]))
        if clean_quantity > outstanding:
            raise ConflictError(
                f"line {clean_line} of {order['code']} has {outstanding} unit(s) "
                f"outstanding; receiving {clean_quantity} would over-receive",
                code="over_receipt",
            )
        store.conn.execute(
            "UPDATE purchase_order_lines SET received_quantity = received_quantity + ?, "
            "updated_at = ? WHERE id = ?",
            (clean_quantity, timeutil.now_stamp(), line["id"]),
        )
        for serial in serials:
            if prefix is None:  # guarded by serial validation above
                raise ValidationError("asset prefix is required with serials", code="missing_field")
            asset = assets.create_asset(
                store,
                actor,
                code=_next_asset_code(store.conn, prefix),
                name=str(line["description"]),
                kind=str(line["kind"]),
                manufacturer=manufacturer or str(order["vendor"]),
                model=model,
                serial_number=serial,
                acquired_on=timeutil.format_date(received),
                purchase_cost_cents=int(str(line["unit_cost_cents"])),
                useful_life_months=useful_life_months,
                zone_code=zone_code,
                salvage_cents=salvage_cents,
                depreciation_method=depreciation_method,
                warranty_months=warranty_months,
                purchase_order_line_id=int(str(line["id"])),
            )
            created_codes.append(str(asset["code"]))
        refreshed = get_order(store.conn, order_code)
        refreshed_lines = records.dict_list(refreshed["lines"], "order lines")
        complete = all(int(str(item["outstanding_quantity"])) == 0 for item in refreshed_lines)
        new_status = "received" if complete else "partially_received"
        store.conn.execute(
            "UPDATE purchase_orders SET status = ?, updated_at = ? WHERE id = ?",
            (new_status, timeutil.now_stamp(), order["id"]),
        )
        store.audit(
            actor,
            "order_receive",
            "purchase_order",
            records.record_id(order),
            {
                "code": order["code"],
                "line": clean_line,
                "quantity": clean_quantity,
                "assets_created": created_codes,
            },
        )
    result = get_order(store.conn, order_code)
    result["assets_created"] = created_codes
    return result
