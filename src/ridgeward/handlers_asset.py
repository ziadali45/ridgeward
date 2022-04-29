"""Handlers for the equipment lifecycle: assets, orders, recalls."""

from __future__ import annotations

import argparse

from ridgeward import assets, procurement, recalls, warranty
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_asset_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    created = assets.create_asset(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        kind=args.kind,
        manufacturer=args.manufacturer,
        model=args.model or "",
        serial_number=args.serial_number,
        acquired_on=args.acquired_on,
        purchase_cost_cents=args.purchase_cost_cents,
        salvage_cents=args.salvage_cents,
        useful_life_months=args.useful_life_months,
        depreciation_method=args.method,
        warranty_months=args.warranty_months,
        equipment_code=args.equipment,
        zone_code=args.zone,
        notes=args.notes or "",
    )
    return created, 0


def cmd_asset_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = assets.list_assets(
        store.conn,
        status=args.status,
        kind=args.kind,
        zone_code=args.zone,
        fully_depreciated=args.fully_depreciated,
        as_of=args.as_of,
        search=args.search,
    )
    return rows, 0


def cmd_asset_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    asset = assets.get_asset(store.conn, args.code, as_of=args.as_of)
    asset["open_recalls"] = assets.open_recall_codes(store.conn, int(str(asset["id"])))
    asset["warranty_claims"] = warranty.claims_for_asset(store.conn, args.code)
    return asset, 0


def cmd_asset_schedule(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return assets.asset_schedule(store.conn, args.code), 0


def cmd_asset_portfolio(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = assets.portfolio(store.conn, as_of=args.as_of)
    return summary, 1 if summary["quarantined"] else 0


def cmd_asset_retire(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    retired = assets.retire_asset(
        store, actor(settings), args.code, reason=args.reason, retired_on=args.retired_on
    )
    return retired, 0


def cmd_asset_dispose(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    disposed = assets.dispose_asset(
        store,
        actor(settings),
        args.code,
        proceeds_cents=args.proceeds_cents,
        disposed_on=args.disposed_on,
    )
    return disposed, 0


def cmd_asset_return(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return assets.return_to_service(store, actor(settings), args.code), 0


def cmd_order_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    order = procurement.create_order(
        store,
        actor(settings),
        code=args.code,
        vendor=args.vendor,
        ordered_on=args.ordered_on,
        expected_on=args.expected_on,
        notes=args.notes or "",
    )
    return order, 0


def cmd_order_line(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    order = procurement.add_line(
        store,
        actor(settings),
        order_code=args.order,
        description=args.description,
        kind=args.kind,
        quantity=args.quantity,
        unit_cost_cents=args.unit_cost_cents,
    )
    return order, 0


def cmd_order_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    order = procurement.advance_order(
        store, actor(settings), args.code, status=args.status, on=args.on
    )
    return order, 0


def cmd_order_receive(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    serials = tuple(part.strip() for part in args.serials.split(",")) if args.serials else ()
    order = procurement.receive_line(
        store,
        actor(settings),
        order_code=args.order,
        line_number=args.line,
        quantity=args.quantity,
        received_on=args.received_on,
        serial_numbers=serials,
        asset_prefix=args.asset_prefix,
        manufacturer=args.manufacturer,
        model=args.model or "",
        zone_code=args.zone,
        salvage_cents=args.salvage_cents,
        useful_life_months=args.useful_life_months,
        depreciation_method=args.method,
        warranty_months=args.warranty_months,
    )
    return order, 0


def cmd_order_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return procurement.get_order(store.conn, args.code), 0


def cmd_order_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = procurement.list_orders(
        store.conn, status=args.status, vendor=args.vendor, overdue_only=args.overdue_only
    )
    return rows, 1 if args.overdue_only and rows else 0


def cmd_recall_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    notice = recalls.issue_recall(
        store,
        actor(settings),
        code=args.code,
        manufacturer=args.manufacturer,
        model=args.model or "",
        serial_prefix=args.serial_prefix or "",
        serial_from=args.serial_from or "",
        serial_to=args.serial_to or "",
        severity=args.severity,
        issued_on=args.issued_on,
        description=args.description or "",
    )
    return notice, 1 if notice["quarantined_count"] else 0


def cmd_recall_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = recalls.list_recalls(store.conn, status=args.status, severity=args.severity)
    return rows, 0


def cmd_recall_affected(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = recalls.affected_assets(store.conn, args.code)
    quarantined = [row for row in rows if row["asset_status"] == "quarantined"]
    return rows, 1 if quarantined else 0


def cmd_recall_clear(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    notice = recalls.clear_recall(
        store,
        actor(settings),
        args.code,
        note=args.note,
        asset_code=args.asset,
        cleared_on=args.cleared_on,
    )
    return notice, 0


def cmd_warranty_file(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    claim = warranty.file_claim(
        store,
        actor(settings),
        code=args.code,
        asset_code=args.asset,
        claimed_on=args.claimed_on,
        description=args.description,
        cost_covered_cents=args.cost_covered_cents,
    )
    return claim, 0


def cmd_warranty_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    claim = warranty.advance_claim(
        store,
        actor(settings),
        args.code,
        status=args.status,
        note=args.note or "",
        on=args.on,
        cost_covered_cents=args.cost_covered_cents,
    )
    return claim, 0
