"""Handlers for the equipment lifecycle: assets, orders, recalls.

Declared as data through the shared handler factories; only the asset
detail (which composes recalls and claims) and the recall-affected
report stay explicit.
"""

from __future__ import annotations

from ridgeward import (
    asset_lifecycle,
    asset_list,
    asset_reports,
    assets,
    procurement,
    procurement_order_flow,
    procurement_receiving,
    recall_clear,
    recalls,
    warranty,
)
from ridgeward import handlers_common as hc

cmd_asset_add = hc.write(
    assets.create_asset,
    "code name kind manufacturer",
    hc.blank("model"),
    "serial_number acquired_on purchase_cost_cents salvage_cents useful_life_months",
    ("depreciation_method", "method"),
    "warranty_months",
    ("equipment_code", "equipment"),
    hc.ZONE,
    hc.NOTES,
)
cmd_asset_list = hc.read(
    asset_list.list_assets,
    "status kind",
    hc.ZONE,
    "fully_depreciated as_of search",
)
cmd_asset_schedule = hc.read(asset_reports.asset_schedule, positional="code")
cmd_asset_portfolio = hc.read(
    asset_reports.portfolio,
    "as_of",
    negative=hc.key_negative("quarantined"),
)
cmd_asset_retire = hc.write(asset_lifecycle.retire_asset, "reason retired_on", positional="code")
cmd_asset_dispose = hc.write(
    asset_lifecycle.dispose_asset,
    "proceeds_cents disposed_on",
    positional="code",
)
cmd_asset_return = hc.write(asset_lifecycle.return_to_service, positional="code")
cmd_order_add = hc.write(procurement.create_order, "code vendor ordered_on expected_on", hc.NOTES)
cmd_order_line = hc.write(
    procurement.add_line,
    ("order_code", "order"),
    "description kind quantity unit_cost_cents",
)
cmd_order_advance = hc.write(procurement_order_flow.advance_order, "status on", positional="code")
cmd_order_receive = hc.write(
    procurement_receiving.receive_line,
    ("order_code", "order"),
    ("line_number", "line"),
    "quantity received_on",
    ("serial_numbers", "serials", hc.split_csv),
    "asset_prefix manufacturer",
    hc.blank("model"),
    hc.ZONE,
    "salvage_cents useful_life_months",
    ("depreciation_method", "method"),
    "warranty_months",
)
cmd_order_show = hc.read(procurement.get_order, positional="code")
cmd_order_list = hc.read(
    procurement_order_flow.list_orders,
    "status vendor overdue_only",
    negative=hc.flag_rows_negative("overdue_only"),
)
cmd_recall_add = hc.write(
    recalls.issue_recall,
    "code manufacturer",
    hc.blank("model"),
    hc.blank("serial_prefix"),
    hc.blank("serial_from"),
    hc.blank("serial_to"),
    "severity issued_on",
    hc.blank("description"),
    negative=hc.key_negative("quarantined_count"),
)
cmd_recall_list = hc.read(recalls.list_recalls, "status severity")
cmd_recall_clear = hc.write(
    recall_clear.clear_recall,
    "note",
    ("asset_code", "asset"),
    "cleared_on",
    positional="code",
)
cmd_warranty_file = hc.write(
    warranty.file_claim,
    "code",
    ("asset_code", "asset"),
    "claimed_on description cost_covered_cents",
)
cmd_warranty_advance = hc.write(
    warranty.advance_claim,
    "status",
    hc.blank("note"),
    "on cost_covered_cents",
    positional="code",
)


cmd_asset_show = hc.detail(
    assets.get_asset,
    ("open_recalls", asset_reports.open_recall_codes, "@id"),
    ("warranty_claims", warranty.claims_for_asset, None),
    getter_fields=("as_of",),
)


cmd_recall_affected = hc.read(
    recall_clear.affected_assets,
    positional="code",
    negative=hc.rows_where("asset_status", "quarantined"),
)
