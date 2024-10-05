"""Handlers for retail shop commands.

Declared as data through the shared handler factories; only the
composed shop, sale-receipt, and purchase-order detail views stay
explicit. Problem reports answer negative: a summary with low
stock or overdue orders, a shrinkage report with any loss in
its window, and a low-only product list that found something at
or below its reorder point.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    retail_order_lines,
    retail_orders,
    retail_products,
    retail_receiving,
    retail_reports,
    retail_return_create,
    retail_returns,
    retail_revenue,
    retail_sale_lines,
    retail_sales,
    retail_sales_settlement,
    retail_shops,
    retail_shrinkage,
    retail_stock_actions,
    retail_suppliers,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_shop_add = hc.write(
    retail_shops.create_shop, fields=("code name kind", hc.ZONE, "status", hc.NOTES)
)
cmd_shop_list = hc.read(retail_shops.list_shops, fields=("status kind", hc.ZONE, "search"))
cmd_shop_update = hc.write(
    retail_shops.update_shop, positional="code", fields=("name kind status notes",)
)
cmd_product_add = hc.write(
    retail_products.create_product,
    fields=(
        "code",
        ("shop_code", "shop"),
        "name category price_cents cost_cents tax_bps stock_units reorder_point status",
        hc.NOTES,
    ),
)
cmd_product_list = hc.read(
    retail_products.list_products,
    fields=(("shop_code", "shop"), "category status low_only search"),
    negative=hc.flag_rows_negative("low_only"),
)
cmd_product_update = hc.write(
    retail_products.update_product,
    positional="code",
    fields=("name category price_cents cost_cents tax_bps reorder_point status notes",),
)
cmd_sale_add = hc.write(
    retail_sales.open_sale,
    fields=(
        "code",
        ("shop_code", "shop"),
        ("customer_name", "customer", hc.text_or_blank),
        "discount_pct discount_reason opened_at",
        hc.NOTES,
    ),
)
cmd_sale_line_add = hc.write(
    retail_sale_lines.add_sale_line,
    fields=(("sale_code", "sale"), ("product_code", "product"), "quantity at"),
)
cmd_sale_list = hc.read(
    retail_sales.list_sales, fields=(("shop_code", "shop"), "status from_on to_on search")
)
cmd_sale_pay = hc.write(
    retail_sales_settlement.pay_sale,
    positional="code",
    fields=("amount_cents method", hc.blank("reference"), "paid_at"),
)
cmd_sale_void = hc.write(
    retail_sales_settlement.void_sale, positional="code", fields=("reason at",)
)
cmd_return_add = hc.write(
    retail_return_create.create_return,
    fields=(
        "code",
        ("sale_code", "sale"),
        ("product_code", "product"),
        "quantity condition method reason",
        ("exchange_product_code", "exchange_product"),
        "exchange_quantity returned_at",
        hc.NOTES,
    ),
)
cmd_stock_count = hc.write(
    retail_stock_actions.count_stock,
    fields=(("product_code", "product"), "counted_units reason at"),
)
cmd_stock_adjust = hc.write(
    retail_stock_actions.adjust_stock,
    fields=(("product_code", "product"), "delta_units kind reason at"),
)
cmd_supplier_add = hc.write(
    retail_suppliers.create_supplier,
    fields=("code name", hc.blank("contact"), "lead_days status", hc.NOTES),
)
cmd_po_add = hc.write(
    retail_orders.create_order,
    fields=("code", ("supplier_code", "supplier"), ("shop_code", "shop"), "expected_on", hc.NOTES),
)
cmd_po_line_add = hc.write(
    retail_order_lines.add_order_line,
    fields=(("order_code", "order"), ("product_code", "product"), "quantity unit_cost_cents"),
)
cmd_po_list = hc.read(
    retail_orders.list_orders,
    fields=(("shop_code", "shop"), ("supplier_code", "supplier"), "status search"),
)
cmd_po_receive = hc.write(
    retail_receiving.receive_order,
    positional="code",
    fields=(("product_code", "product"), "quantity actual_unit_cost_cents at"),
)
cmd_summary = hc.attention_read(retail_reports.summary, "as_of")
cmd_revenue = hc.read(retail_revenue.revenue, fields=("by from_on to_on",))
cmd_shrinkage = hc.attention_read(
    retail_shrinkage.shrinkage_report, ("shop_code", "shop"), "from_on to_on"
)


cmd_shop_show = hc.detail(
    retail_shops.get_shop,
    ("products", retail_products.list_products, "shop_code"),
    ("low_stock", retail_products.list_products, ("shop_code", {"low_only": True})),
    ("open_sales_list", retail_sales.list_sales, ("shop_code", {"status": "open"})),
    ("orders", retail_orders.list_orders, "shop_code"),
)


def cmd_sale_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    sale = retail_sales.get_sale(store.conn, args.code)
    sale_pk = int(str(sale["id"]))
    sale["lines"] = retail_sales.sale_lines(store.conn, sale)
    sale["payments"] = retail_sales.sale_payments(store.conn, sale_pk)
    sale["returns"] = retail_returns.list_returns(store.conn, sale_pk)
    sale["receipt"] = {
        "shop_code": sale["shop_code"],
        "sale_code": sale["code"],
        "customer_name": sale["customer_name"],
        "status": sale["status"],
        "discount_pct": sale["discount_pct"],
        "gross_cents": sale["gross_cents"],
        "discount_cents": sale["discount_cents"],
        "tax_cents": sale["tax_cents"],
        "total_cents": sale["total_cents"],
        "paid_cents": sale["paid_cents"],
        "change_cents": sale["change_cents"],
        "balance_cents": sale["balance_cents"],
        "refunded_cents": sale["refunded_cents"],
        "net_total_cents": sale["net_total_cents"],
        "opened_at": sale["opened_at"],
        "completed_at": sale["completed_at"],
    }
    return sale, 0


cmd_po_show = hc.detail(retail_orders.get_order, ("lines", retail_orders.order_lines, "@id"))
