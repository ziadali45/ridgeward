"""Handlers for ticketing commands.

Declared as data through the shared handler factories; only the
composed detail views stay explicit. A refused scan is recorded
and still answers negative, as do the problem reports.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    ticket_gates,
    ticket_passes,
    ticket_products,
    ticket_reports,
    ticket_sales,
    ticket_scans,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_product_add = hc.write(
    ticket_products.create_product,
    fields=(
        "code name kind price_cents age_band validity_days points min_age max_age",
        ("zone_code", "zone"),
        "refund_cutoff_on",
        hc.NOTES,
    ),
)
cmd_product_list = hc.read(
    ticket_products.list_products,
    fields=("status kind age_band", hc.ZONE, "search"),
)
cmd_product_update = hc.write(
    ticket_products.update_product,
    positional=("code",),
    fields=("name price_cents status notes",),
)
cmd_blackout_add = hc.write(
    ticket_products.add_blackout,
    fields=(("product_code", "product"), "blackout_on reason", hc.NOTES),
)
cmd_blackout_list = hc.read(
    ticket_products.list_blackouts,
    fields=(("product_code", "product"), "from_on to_on"),
)
cmd_blackout_remove = hc.write(
    ticket_products.remove_blackout,
    fields=(("product_code", "product"), "blackout_on"),
)
cmd_gate_add = hc.write(
    ticket_gates.create_gate,
    fields=("code", hc.ZONE, "name points_cost duplicate_window_minutes status", hc.NOTES),
)
cmd_gate_list = hc.read(ticket_gates.list_gates, fields=("status", hc.ZONE, "search"))
cmd_gate_update = hc.write(
    ticket_gates.update_gate,
    positional=("code",),
    fields=("name points_cost duplicate_window_minutes status notes",),
)
cmd_sell = hc.write(
    ticket_sales.sell_pass,
    positional=("code",),
    fields=(
        ("product_code", "product"),
        ("holder_name", "holder"),
        "birth_date channel sold_on valid_from discount_pct commission_pct",
        ("partner_name", "partner"),
        hc.NOTES,
    ),
)
cmd_pass_list = hc.read(
    ticket_passes.list_passes,
    fields=(
        "status",
        ("product_code", "product"),
        "kind age_band channel search",
    ),
)
cmd_pass_status = hc.write(
    ticket_passes.set_pass_status, positional=("code", "status"), fields=("on",)
)
cmd_pass_expire = hc.write(
    ticket_passes.expire_passes, fields=("as_of",), negative=hc.key_negative("expired_count")
)
cmd_sale_list = hc.read(
    ticket_sales.list_sales,
    fields=("channel", ("product_code", "product"), "from_on to_on search"),
)
cmd_sale_show = hc.read(ticket_sales.get_sale, positional=("code",))
cmd_refund = hc.write(ticket_sales.refund_pass, positional=("code",), fields=("on reason",))


def _scan_refused(payload: object, _args: argparse.Namespace) -> bool:
    return isinstance(payload, dict) and payload.get("result") == "refused"


cmd_scan = hc.write(
    ticket_scans.record_scan,
    fields=(("pass_code", "pass"), ("gate_code", "gate"), "at", hc.NOTES),
    negative=_scan_refused,
)
cmd_scan_list = hc.read(
    ticket_scans.list_scans,
    fields=(
        ("pass_code", "pass"),
        ("gate_code", "gate"),
        "result reason from_on to_on",
    ),
)
cmd_summary = hc.read(
    ticket_reports.summary, fields=("as_of",), negative=hc.key_negative("attention")
)
cmd_revenue = hc.read(ticket_reports.revenue, fields=("by from_on to_on",))
cmd_gate_report = hc.read(
    ticket_reports.gate_report,
    fields=("from_on to_on",),
    negative=hc.key_negative("refusals_total"),
)
cmd_expiring = hc.read(
    ticket_reports.expiring, fields=("as_of within_days",), negative=hc.rows_negative
)
cmd_points_liability = hc.read(ticket_reports.points_liability, fields=("as_of",))


def cmd_product_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    product = ticket_products.get_product(store.conn, args.code)
    product["blackouts"] = ticket_products.list_blackouts(store.conn, product_code=args.code)
    return product, 0


def cmd_pass_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    holder_pass = ticket_passes.get_pass(store.conn, args.code)
    holder_pass["sale"] = ticket_sales.get_sale(store.conn, args.code)
    holder_pass["scans"] = ticket_scans.list_scans(store.conn, pass_code=args.code)
    return holder_pass, 0
