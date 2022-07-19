"""Argument definitions for the ticketing group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_ticketing choice
tuple, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_ticketing as h
from ridgeward import vocab_ticketing
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "product-add",
        "register a pass product: kind, price, age band, zone scope",
        h.cmd_product_add,
        "code --name! --kind!:PRODUCT_KINDS --price-cents!:int "
        "--age-band:adult:AGE_BANDS --validity-days:int --points:int "
        "--min-age:int --max-age:int --zone --refund-cutoff-on --notes",
    ),
    (
        "product-list",
        "pass products with sales, active passes, and blackout counts",
        h.cmd_product_list,
        "--status:PRODUCT_STATUSES --kind:PRODUCT_KINDS --age-band:AGE_BANDS "
        "--zone --search",
    ),
    ("product-show", "one pass product with its blackout dates", h.cmd_product_show, "code"),
    (
        "product-update",
        "correct product name or price, or retire/reactivate it",
        h.cmd_product_update,
        "code --name --price-cents:int --status:PRODUCT_STATUSES --notes",
    ),
    (
        "blackout-add",
        "black out one date for a product; scans that day are refused",
        h.cmd_blackout_add,
        "--product! --blackout-on! --reason! --notes",
    ),
    (
        "blackout-list",
        "blackout dates by product and date range",
        h.cmd_blackout_list,
        "--product --from-on --to-on",
    ),
    (
        "blackout-remove",
        "lift one product blackout date",
        h.cmd_blackout_remove,
        "--product! --blackout-on!",
    ),
    (
        "gate-add",
        "register an entry gate in a zone with its points cost",
        h.cmd_gate_add,
        "code --zone! --name! --points-cost:int=1 "
        "--duplicate-window-minutes:int=5 --status:open:GATE_STATUSES --notes",
    ),
    (
        "gate-list",
        "entry gates with scan totals",
        h.cmd_gate_list,
        "--status:GATE_STATUSES --zone --search",
    ),
    (
        "gate-update",
        "correct a gate, reprice its points cost, or open/close it",
        h.cmd_gate_update,
        "code --name --points-cost:int --duplicate-window-minutes:int "
        "--status:GATE_STATUSES --notes",
    ),
    (
        "sell",
        "sell a pass to a named holder; age band checked at sale",
        h.cmd_sell,
        "code --product! --holder! --birth-date! --channel:window:CHANNELS "
        "--sold-on --valid-from --discount-pct:int=0 --commission-pct:int "
        "--partner --notes",
    ),
    (
        "pass-list",
        "passes sold, with validity, points, and scan totals",
        h.cmd_pass_list,
        "--status:PASS_STATUSES --product --kind:PRODUCT_KINDS "
        "--age-band:AGE_BANDS --channel:CHANNELS --search",
    ),
    ("pass-show", "one pass with its sale and scan history", h.cmd_pass_show, "code"),
    (
        "pass-status",
        "suspend, report lost, or reinstate a pass",
        h.cmd_pass_status,
        "code status:PASS_MANUAL_STATUSES --on",
    ),
    (
        "pass-expire",
        "expire active passes past validity; exits 1 when any expire",
        h.cmd_pass_expire,
        "--as-of",
    ),
    (
        "sale-list",
        "pass sales with exact-cent discount, commission, and refunds",
        h.cmd_sale_list,
        "--channel:CHANNELS --product --from-on --to-on --search",
    ),
    ("sale-show", "the sale behind one pass", h.cmd_sale_show, "code"),
    (
        "refund",
        "refund a pass pro-rata by unused days or points",
        h.cmd_refund,
        "code --on --reason!",
    ),
    (
        "scan",
        "scan a pass at a gate; a refusal is recorded and exits 1",
        h.cmd_scan,
        "--pass! --gate! --at --notes",
    ),
    (
        "scan-list",
        "gate scans by pass, gate, result, reason, and date",
        h.cmd_scan_list,
        "--pass --gate --result:SCAN_RESULTS --reason:SCAN_REASONS --from-on --to-on",
    ),
    (
        "summary",
        "ticketing counts for a day; exits 1 on refusals or stale passes",
        h.cmd_summary,
        "--as-of",
    ),
    (
        "revenue",
        "exact-cent revenue by product, channel, or day",
        h.cmd_revenue,
        "--by:product:REVENUE_GROUPINGS --from-on --to-on",
    ),
    (
        "gate-report",
        "scans per gate with refusal reasons; exits 1 on any refusal",
        h.cmd_gate_report,
        "--from-on --to-on",
    ),
    (
        "expiring",
        "active passes ending within a window; exits 1 when any",
        h.cmd_expiring,
        "--as-of --within-days:int=7",
    ),
    (
        "points-liability",
        "outstanding points and the cents owed honouring them",
        h.cmd_points_liability,
        "--as-of",
    ),
)


def add_ticketing_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    add_spec_group(
        sub,
        name="ticket",
        help_text="pass products, sales, gate scans, and ticketing reports",
        dest="ticket_command",
        leaves=_LEAVES,
        vocab=vocab_ticketing,
    )
