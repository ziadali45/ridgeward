"""Argument definitions for the retail group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_retail choice
tuple, ``--flag:flag`` a boolean switch, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_retail as h
from ridgeward import vocab_retail
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "shop-add",
        "register a retail shop in a zone; opening is earned later",
        h.cmd_shop_add,
        "code --name! --kind!:SHOP_KINDS --zone! --status:closed:SHOP_STATUSES --notes",
    ),
    (
        "shop-list",
        "retail shops with product, stock, and low-stock counts",
        h.cmd_shop_list,
        "--status:SHOP_STATUSES --kind:SHOP_KINDS --zone --search",
    ),
    (
        "shop-show",
        "one shop with products, low stock, open sales, and orders",
        h.cmd_shop_show,
        "code",
    ),
    (
        "shop-update",
        "correct a shop or open/close it; open sales block closing",
        h.cmd_shop_update,
        "code --name --kind:SHOP_KINDS --status:SHOP_STATUSES --notes",
    ),
    (
        "product-add",
        "add a SKU: exact-cent price and cost, tax bps, stock, reorder point",
        h.cmd_product_add,
        "code --shop! --name! --category!:PRODUCT_CATEGORIES --price-cents!:int "
        "--cost-cents:int=0 --tax-bps:int=875 --stock-units:int=0 "
        "--reorder-point:int=0 --status:active:PRODUCT_STATUSES --notes",
    ),
    (
        "product-list",
        "products with margin and low-stock shortfalls; low-only exits 1",
        h.cmd_product_list,
        "--shop --category:PRODUCT_CATEGORIES --status:PRODUCT_STATUSES --low-only:flag --search",
    ),
    (
        "product-update",
        "reprice a SKU, move its reorder point, or discontinue it",
        h.cmd_product_update,
        "code --name --category:PRODUCT_CATEGORIES --price-cents:int "
        "--cost-cents:int --tax-bps:int --reorder-point:int "
        "--status:PRODUCT_STATUSES --notes",
    ),
    (
        "sale-add",
        "open a sale at an open shop; discount capped, reason past staff rate",
        h.cmd_sale_add,
        "code --shop! --customer --discount-pct:int=0 --discount-reason --opened-at --notes",
    ),
    (
        "sale-line-add",
        "ring a product onto an open sale; stock leaves the shelf now",
        h.cmd_sale_line_add,
        "--sale! --product! --quantity:int=1 --at",
    ),
    (
        "sale-list",
        "sales with exact gross, discount, tax, total, paid, and balance",
        h.cmd_sale_list,
        "--shop --status:SALE_STATUSES --from-on --to-on --search",
    ),
    (
        "sale-show",
        "one sale as a receipt with lines, payments, and returns",
        h.cmd_sale_show,
        "code",
    ),
    (
        "sale-pay",
        "pay toward a sale; completed is earned when payments cover it",
        h.cmd_sale_pay,
        "code --amount-cents!:int --method:card:PAYMENT_METHODS --reference --paid-at",
    ),
    (
        "sale-void",
        "void an open unpaid sale with a reason; stock goes back",
        h.cmd_sale_void,
        "code --reason --at",
    ),
    (
        "return-add",
        "return or exchange within the window; exact refund, restock or damaged",
        h.cmd_return_add,
        "code --sale! --product! --quantity!:int "
        "--condition:restockable:RETURN_CONDITIONS --method:card:PAYMENT_METHODS "
        "--reason --exchange-product --exchange-quantity:int=0 --returned-at --notes",
    ),
    (
        "stock-count",
        "count the shelf; exact variance, shortfall is shrinkage",
        h.cmd_stock_count,
        "--product! --counted-units!:int --reason --at",
    ),
    (
        "stock-adjust",
        "receive, damage, shrink, correct, or transfer stock by signed units",
        h.cmd_stock_adjust,
        "--product! --delta-units!:int --kind:receive:ADJUSTMENT_KINDS --reason --at",
    ),
    (
        "supplier-add",
        "register a supplier with contact and lead days",
        h.cmd_supplier_add,
        "code --name! --contact --lead-days:int=7 --status:active:SUPPLIER_STATUSES --notes",
    ),
    (
        "po-add",
        "raise a purchase order for a shop against an active supplier",
        h.cmd_po_add,
        "code --supplier! --shop! --expected-on --notes",
    ),
    (
        "po-line-add",
        "add an expected-cost line to an open purchase order",
        h.cmd_po_line_add,
        "--order! --product! --quantity!:int --unit-cost-cents!:int",
    ),
    (
        "po-list",
        "purchase orders with outstanding units and cost variance",
        h.cmd_po_list,
        "--shop --supplier --status:ORDER_STATUSES --search",
    ),
    ("po-show", "one purchase order with its lines", h.cmd_po_show, "code"),
    (
        "po-receive",
        "receive units in part or full; actual cost variance is exact",
        h.cmd_po_receive,
        "code --product! --quantity!:int --actual-unit-cost-cents:int --at",
    ),
    (
        "summary",
        "retail day counts, revenue, margin, low stock; exits 1 on problems",
        h.cmd_summary,
        "--as-of",
    ),
    (
        "revenue",
        "completed-sale revenue and margin by shop, category, or day",
        h.cmd_revenue,
        "--by:shop:REVENUE_GROUPINGS --from-on --to-on",
    ),
    (
        "shrinkage-report",
        "damage, shrinkage, count losses by shop and kind; exits 1 on any",
        h.cmd_shrinkage,
        "--shop --from-on --to-on",
    ),
)


def add_retail_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    add_spec_group(
        sub,
        name="retail",
        help_text="shops, products, sales, returns, stock, and purchase orders",
        dest="retail_command",
        leaves=_LEAVES,
        vocab=vocab_retail,
    )
