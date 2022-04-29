"""Argument definitions for the equipment-lifecycle (asset) group."""

from __future__ import annotations

import argparse

from ridgeward import handlers_asset, vocab


def add_asset_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser(
        "asset", help="asset register, procurement, depreciation, recalls, warranty"
    )
    g = group.add_subparsers(dest="asset_command", required=True)

    add = g.add_parser("add", help="register a capital asset")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", choices=vocab.EQUIPMENT_KINDS)
    add.add_argument("--manufacturer", required=True)
    add.add_argument("--model")
    add.add_argument("--serial-number", required=True)
    add.add_argument("--acquired-on", required=True)
    add.add_argument("--purchase-cost-cents", type=int, required=True)
    add.add_argument("--salvage-cents", type=int, default=0)
    add.add_argument("--useful-life-months", type=int, required=True)
    add.add_argument("--method", default="straight_line", choices=vocab.DEPRECIATION_METHODS)
    add.add_argument("--warranty-months", type=int, default=12)
    add.add_argument("--equipment")
    add.add_argument("--zone")
    add.add_argument("--notes")
    add.set_defaults(handler=handlers_asset.cmd_asset_add)

    listing = g.add_parser("list", help="list assets with book values")
    listing.add_argument("--status", choices=vocab.ASSET_STATUSES)
    listing.add_argument("--kind", choices=vocab.EQUIPMENT_KINDS)
    listing.add_argument("--zone")
    listing.add_argument("--fully-depreciated", action="store_true")
    listing.add_argument("--as-of")
    listing.add_argument("--search")
    listing.set_defaults(handler=handlers_asset.cmd_asset_list)

    show = g.add_parser("show", help="one asset, valuation, recalls, claims")
    show.add_argument("code")
    show.add_argument("--as-of")
    show.set_defaults(handler=handlers_asset.cmd_asset_show)

    schedule = g.add_parser("schedule", help="monthly depreciation schedule")
    schedule.add_argument("code")
    schedule.set_defaults(handler=handlers_asset.cmd_asset_schedule)

    portfolio = g.add_parser("portfolio", help="portfolio value by status and kind")
    portfolio.add_argument("--as-of")
    portfolio.set_defaults(handler=handlers_asset.cmd_asset_portfolio)

    retire = g.add_parser("retire", help="retire an asset with a reason")
    retire.add_argument("code")
    retire.add_argument("--reason", required=True)
    retire.add_argument("--retired-on")
    retire.set_defaults(handler=handlers_asset.cmd_asset_retire)

    dispose = g.add_parser("dispose", help="dispose of a retired asset")
    dispose.add_argument("code")
    dispose.add_argument("--proceeds-cents", type=int, required=True)
    dispose.add_argument("--disposed-on")
    dispose.set_defaults(handler=handlers_asset.cmd_asset_dispose)

    back = g.add_parser("return", help="return a cleared asset to service")
    back.add_argument("code")
    back.set_defaults(handler=handlers_asset.cmd_asset_return)

    order_add = g.add_parser("order-add", help="draft a purchase order")
    order_add.add_argument("code")
    order_add.add_argument("--vendor", required=True)
    order_add.add_argument("--ordered-on")
    order_add.add_argument("--expected-on")
    order_add.add_argument("--notes")
    order_add.set_defaults(handler=handlers_asset.cmd_order_add)

    order_line = g.add_parser("order-line", help="add a priced line to a draft order")
    order_line.add_argument("--order", required=True)
    order_line.add_argument("--description", required=True)
    order_line.add_argument("--kind", required=True, choices=vocab.EQUIPMENT_KINDS)
    order_line.add_argument("--quantity", type=int, required=True)
    order_line.add_argument("--unit-cost-cents", type=int, required=True)
    order_line.set_defaults(handler=handlers_asset.cmd_order_line)

    order_advance = g.add_parser("order-advance", help="send or cancel a purchase order")
    order_advance.add_argument("code")
    order_advance.add_argument("status", choices=vocab.PURCHASE_ORDER_STATUSES)
    order_advance.add_argument("--on")
    order_advance.set_defaults(handler=handlers_asset.cmd_order_advance)

    order_receive = g.add_parser("order-receive", help="receive units against an order line")
    order_receive.add_argument("--order", required=True)
    order_receive.add_argument("--line", type=int, required=True)
    order_receive.add_argument("--quantity", type=int, required=True)
    order_receive.add_argument("--received-on")
    order_receive.add_argument("--serials", help="comma-separated serials, one per unit")
    order_receive.add_argument("--asset-prefix")
    order_receive.add_argument("--manufacturer")
    order_receive.add_argument("--model")
    order_receive.add_argument("--zone")
    order_receive.add_argument("--salvage-cents", type=int, default=0)
    order_receive.add_argument("--useful-life-months", type=int, default=60)
    order_receive.add_argument(
        "--method", default="straight_line", choices=vocab.DEPRECIATION_METHODS
    )
    order_receive.add_argument("--warranty-months", type=int, default=12)
    order_receive.set_defaults(handler=handlers_asset.cmd_order_receive)

    order_show = g.add_parser("order-show", help="one purchase order with lines and totals")
    order_show.add_argument("code")
    order_show.set_defaults(handler=handlers_asset.cmd_order_show)

    order_list = g.add_parser("order-list", help="list purchase orders")
    order_list.add_argument("--status", choices=vocab.PURCHASE_ORDER_STATUSES)
    order_list.add_argument("--vendor")
    order_list.add_argument("--overdue-only", action="store_true")
    order_list.set_defaults(handler=handlers_asset.cmd_order_list)

    recall_add = g.add_parser("recall-add", help="issue a recall and quarantine matches")
    recall_add.add_argument("code")
    recall_add.add_argument("--manufacturer", required=True)
    recall_add.add_argument("--model")
    recall_add.add_argument("--serial-prefix")
    recall_add.add_argument("--serial-from")
    recall_add.add_argument("--serial-to")
    recall_add.add_argument("--severity", required=True, choices=vocab.RECALL_SEVERITIES)
    recall_add.add_argument("--issued-on")
    recall_add.add_argument("--description")
    recall_add.set_defaults(handler=handlers_asset.cmd_recall_add)

    recall_list = g.add_parser("recall-list", help="list recall notices")
    recall_list.add_argument("--status", choices=vocab.RECALL_STATUSES)
    recall_list.add_argument("--severity", choices=vocab.RECALL_SEVERITIES)
    recall_list.set_defaults(handler=handlers_asset.cmd_recall_list)

    recall_affected = g.add_parser("recall-affected", help="assets caught by recalls")
    recall_affected.add_argument("code", nargs="?")
    recall_affected.set_defaults(handler=handlers_asset.cmd_recall_affected)

    recall_clear = g.add_parser("recall-clear", help="clear recalls after inspection")
    recall_clear.add_argument("code")
    recall_clear.add_argument("--note", required=True)
    recall_clear.add_argument("--asset")
    recall_clear.add_argument("--cleared-on")
    recall_clear.set_defaults(handler=handlers_asset.cmd_recall_clear)

    warranty_file = g.add_parser("warranty-file", help="file a warranty claim")
    warranty_file.add_argument("code")
    warranty_file.add_argument("--asset", required=True)
    warranty_file.add_argument("--claimed-on")
    warranty_file.add_argument("--description", required=True)
    warranty_file.add_argument("--cost-covered-cents", type=int, default=0)
    warranty_file.set_defaults(handler=handlers_asset.cmd_warranty_file)

    warranty_advance = g.add_parser("warranty-advance", help="approve, deny, or resolve a claim")
    warranty_advance.add_argument("code")
    warranty_advance.add_argument("status", choices=vocab.WARRANTY_STATUSES)
    warranty_advance.add_argument("--note")
    warranty_advance.add_argument("--on")
    warranty_advance.add_argument("--cost-covered-cents", type=int)
    warranty_advance.set_defaults(handler=handlers_asset.cmd_warranty_advance)
