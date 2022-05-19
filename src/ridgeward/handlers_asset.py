"""Handlers for the equipment lifecycle: assets, orders, recalls.

Declared as data through the shared handler factories; only the asset
detail (which composes recalls and claims) and the recall-affected
report stay explicit.
"""

from __future__ import annotations

import argparse

from ridgeward import assets, procurement, recalls, warranty
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_asset_add = hc.write(
    assets.create_asset,
    fields=(
        "code name kind manufacturer",
        ("model", "model", hc.text_or_blank),
        "serial_number acquired_on purchase_cost_cents salvage_cents useful_life_months",
        ("depreciation_method", "method"),
        "warranty_months",
        ("equipment_code", "equipment"),
        hc.ZONE,
        hc.NOTES,
    ),
)
cmd_asset_list = hc.read(
    assets.list_assets,
    fields=(
        "status kind",
        hc.ZONE,
        "fully_depreciated as_of search",
    ),
)
cmd_asset_schedule = hc.read(assets.asset_schedule, positional=("code",))
cmd_asset_portfolio = hc.read(
    assets.portfolio, fields=("as_of",), negative=hc.key_negative("quarantined")
)
cmd_asset_retire = hc.write(
    assets.retire_asset, positional=("code",), fields=("reason", "retired_on")
)
cmd_asset_dispose = hc.write(
    assets.dispose_asset,
    positional=("code",),
    fields=("proceeds_cents", "disposed_on"),
)
cmd_asset_return = hc.write(assets.return_to_service, positional=("code",))
cmd_order_add = hc.write(
    procurement.create_order,
    fields=(
        "code vendor ordered_on expected_on",
        hc.NOTES,
    ),
)
cmd_order_line = hc.write(
    procurement.add_line,
    fields=(
        ("order_code", "order"),
        "description kind quantity unit_cost_cents",
    ),
)
cmd_order_advance = hc.write(
    procurement.advance_order, positional=("code",), fields=("status", "on")
)
cmd_order_receive = hc.write(
    procurement.receive_line,
    fields=(
        ("order_code", "order"),
        ("line_number", "line"),
        "quantity received_on",
        ("serial_numbers", "serials", hc.split_csv),
        "asset_prefix manufacturer",
        ("model", "model", hc.text_or_blank),
        hc.ZONE,
        "salvage_cents useful_life_months",
        ("depreciation_method", "method"),
        "warranty_months",
    ),
)
cmd_order_show = hc.read(procurement.get_order, positional=("code",))
cmd_order_list = hc.read(
    procurement.list_orders,
    fields=("status", "vendor", "overdue_only"),
    negative=hc.flag_rows_negative("overdue_only"),
)
cmd_recall_add = hc.write(
    recalls.issue_recall,
    fields=(
        "code manufacturer",
        ("model", "model", hc.text_or_blank),
        ("serial_prefix", "serial_prefix", hc.text_or_blank),
        ("serial_from", "serial_from", hc.text_or_blank),
        ("serial_to", "serial_to", hc.text_or_blank),
        "severity issued_on",
        ("description", "description", hc.text_or_blank),
    ),
    negative=hc.key_negative("quarantined_count"),
)
cmd_recall_list = hc.read(recalls.list_recalls, fields=("status", "severity"))
cmd_recall_clear = hc.write(
    recalls.clear_recall,
    positional=("code",),
    fields=("note", ("asset_code", "asset"), "cleared_on"),
)
cmd_warranty_file = hc.write(
    warranty.file_claim,
    fields=(
        "code",
        ("asset_code", "asset"),
        "claimed_on description cost_covered_cents",
    ),
)
cmd_warranty_advance = hc.write(
    warranty.advance_claim,
    positional=("code",),
    fields=("status", ("note", "note", hc.text_or_blank), "on", "cost_covered_cents"),
)


def cmd_asset_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    asset = assets.get_asset(store.conn, args.code, as_of=args.as_of)
    asset["open_recalls"] = assets.open_recall_codes(store.conn, int(str(asset["id"])))
    asset["warranty_claims"] = warranty.claims_for_asset(store.conn, args.code)
    return asset, 0


def cmd_recall_affected(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    rows = recalls.affected_assets(store.conn, args.code)
    quarantined = [row for row in rows if row["asset_status"] == "quarantined"]
    return rows, 1 if quarantined else 0
