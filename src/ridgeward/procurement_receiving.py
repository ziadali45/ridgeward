"""Procurement receiving: deliveries against patrol equipment orders.

procurement drafts, sends, and advances the order; this module
receives it line by line. Over-receiving is refused, and a
receipt carrying serial numbers registers one capital asset
per serial in the same transaction, so stock and the asset
register can never disagree about what arrived."""

from __future__ import annotations

from datetime import date

from ridgeward import assets, records, timeutil, validation
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.procurement import get_order
from ridgeward.store import Store


def _next_asset_code(conn: records.Connection, prefix: str) -> str:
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


def _clean_serials(
    serial_numbers: tuple[str, ...], quantity: int, asset_prefix: str | None
) -> tuple[tuple[str, ...], str | None]:
    """Serials for asset registration: one distinct serial per unit."""
    serials = tuple(
        validation.require_text(serial, "serial_number", max_length=64) for serial in serial_numbers
    )
    if serials and len(serials) != quantity:
        raise ValidationError(
            f"received {quantity} unit(s) but {len(serials)} serial number(s) given; "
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
    return serials, prefix


def _require_receivable_line(
    order: dict[str, object], received: date, clean_line: int, clean_quantity: int
) -> dict[str, object]:
    """The order line a receipt may land on, or the refusal it earns."""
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
    return line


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
    serials, prefix = _clean_serials(serial_numbers, clean_quantity, asset_prefix)
    created_codes: list[str] = []
    with store.write_transaction():
        order = get_order(store.conn, order_code)
        line = _require_receivable_line(order, received, clean_line, clean_quantity)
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
        store.update_stamped(
            actor,
            "order_receive",
            "purchase_order",
            records.record_id(order),
            "UPDATE purchase_orders SET status = ?, updated_at = ? WHERE id = ?",
            (new_status,),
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
