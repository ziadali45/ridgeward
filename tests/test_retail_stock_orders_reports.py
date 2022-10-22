"""Retail stock, purchase orders, and reports: variance and shrinkage."""

from __future__ import annotations

from conftest import Cli
from retail_support import (
    DAY,
    completed_sale,
    leaf_answer,
    leaf_error,
    leaf_ok,
    pay,
    ring,
    seed_sale,
)


def test_stock_counts_book_exact_variance_and_shrinkage(retail_cli: Cli) -> None:
    leaf_error(
        retail_cli,
        "reason_required",
        "stock-count",
        exit_code=2,
        product="GLOVE-01",
        counted_units="3",
    )
    counted = leaf_ok(
        retail_cli,
        "stock-count",
        product="GLOVE-01",
        counted_units="3",
        reason="shelf audit",
        at=f"{DAY}T18:00",
    )
    assert isinstance(counted, dict)
    assert counted["kind"] == "count_loss" and counted["variance_units"] == -2
    assert counted["shrinkage_units"] == 2 and counted["shrinkage_cents"] == 3000
    assert counted["stock_after"] == 3 and counted["low_stock"] is True
    assert counted["shortfall_units"] == 3  # back above reorder point 5
    matched = leaf_ok(retail_cli, "stock-count", product="WAX-01", counted_units="20")
    assert isinstance(matched, dict)
    assert matched["kind"] == "count_match" and matched["variance_units"] == 0
    assert matched["shrinkage_cents"] == 0
    gained = leaf_ok(
        retail_cli, "stock-count", product="SKI-01", counted_units="12", reason="found in back room"
    )
    assert isinstance(gained, dict)
    assert gained["kind"] == "count_gain" and gained["variance_units"] == 2
    assert gained["cost_cents"] == 60000  # two pairs at 30000 cost
    # Adjustments: sign must agree with kind, losses state why.
    leaf_error(
        retail_cli,
        "movement_sign_mismatch",
        "stock-adjust",
        product="WAX-01",
        delta_units="4",
        kind="damage",
        reason="crushed",
    )
    leaf_error(
        retail_cli,
        "movement_sign_mismatch",
        "stock-adjust",
        product="WAX-01",
        delta_units="-4",
        kind="receive",
    )
    leaf_error(retail_cli, "no_changes", "stock-adjust", product="WAX-01", delta_units="0")
    leaf_error(
        retail_cli,
        "reason_required",
        "stock-adjust",
        exit_code=2,
        product="WAX-01",
        delta_units="-4",
        kind="shrinkage",
    )
    damaged = leaf_ok(
        retail_cli,
        "stock-adjust",
        product="WAX-01",
        delta_units="-4",
        kind="damage",
        reason="crushed box",
    )
    assert isinstance(damaged, dict)
    assert damaged["stock_after"] == 16 and damaged["cost_cents"] == 2000
    leaf_error(
        retail_cli,
        "insufficient_stock",
        "stock-adjust",
        product="WAX-01",
        delta_units="-17",
        kind="transfer_out",
    )


def test_purchase_orders_receive_partially_at_exact_variance(retail_cli: Cli) -> None:
    supplier = leaf_ok(retail_cli, "supplier-add", "SUP-01", name="Alpine Supply", lead_days="5")
    assert isinstance(supplier, dict) and supplier["status"] == "active"
    leaf_ok(retail_cli, "supplier-add", "SUP-OLD", name="Old Supply", status="inactive")
    leaf_error(
        retail_cli, "supplier_inactive", "po-add", "PO-X", supplier="SUP-OLD", shop="SUMMIT-SHOP"
    )
    order = leaf_ok(
        retail_cli,
        "po-add",
        "PO-01",
        supplier="SUP-01",
        shop="SUMMIT-SHOP",
        expected_on="2026-01-05",
    )
    assert isinstance(order, dict) and order["status"] == "open"
    leaf_ok(
        retail_cli,
        "po-line-add",
        order="PO-01",
        product="GLOVE-01",
        quantity="10",
        unit_cost_cents="1400",
    )
    merged = leaf_ok(
        retail_cli,
        "po-line-add",
        order="PO-01",
        product="GLOVE-01",
        quantity="5",
        unit_cost_cents="1400",
    )
    assert isinstance(merged, dict) and merged["units_ordered"] == 15
    leaf_error(
        retail_cli,
        "po_line_cost_conflict",
        "po-line-add",
        order="PO-01",
        product="GLOVE-01",
        quantity="1",
        unit_cost_cents="1500",
    )
    leaf_ok(
        retail_cli,
        "po-line-add",
        order="PO-01",
        product="WAX-01",
        quantity="20",
        unit_cost_cents="450",
    )
    shown = leaf_ok(retail_cli, "po-show", "PO-01")
    assert isinstance(shown, dict)
    # 15 gloves at 1400 plus 20 wax at 450.
    assert shown["expected_cost_cents"] == 30000 and shown["units_outstanding"] == 35
    assert shown["overdue"] is True  # expected 2026-01-05, still open
    received = leaf_ok(
        retail_cli,
        "po-receive",
        "PO-01",
        product="GLOVE-01",
        quantity="6",
        actual_unit_cost_cents="1450",
        at=f"{DAY}T09:00",
    )
    assert isinstance(received, dict)
    assert received["status"] == "partial" and received["stock_units"] == 11
    assert received["receipt_cost_cents"] == 8700
    assert received["receipt_variance_cents"] == 300  # 6 units, 50 over each
    assert received["units_outstanding"] == 29
    leaf_error(
        retail_cli,
        "order_not_open",
        "po-line-add",
        order="PO-01",
        product="SKI-01",
        quantity="1",
        unit_cost_cents="29000",
    )
    leaf_error(
        retail_cli,
        "receive_exceeds_ordered",
        "po-receive",
        "PO-01",
        product="GLOVE-01",
        quantity="10",
    )
    leaf_ok(
        retail_cli,
        "po-receive",
        "PO-01",
        product="GLOVE-01",
        quantity="9",
        actual_unit_cost_cents="1400",
    )
    done = leaf_ok(retail_cli, "po-receive", "PO-01", product="WAX-01", quantity="20")
    assert isinstance(done, dict)
    assert done["status"] == "received" and done["units_outstanding"] == 0
    assert done["received_cost_cents"] == 30300 and done["cost_variance_cents"] == 300
    assert done["overdue"] is False
    leaf_error(retail_cli, "order_received", "po-receive", "PO-01", product="WAX-01", quantity="1")
    orders = leaf_ok(retail_cli, "po-list", status="received")
    assert isinstance(orders, list) and [row["code"] for row in orders] == ["PO-01"]


def test_summary_revenue_and_shrinkage_reports(retail_cli: Cli) -> None:
    completed_sale(retail_cli)  # skis: gross 50000, tax 4375, total 54375
    seed_sale(retail_cli, "SALE-02")
    ring(retail_cli, "SALE-02", "WAX-01", 2)
    pay(retail_cli, "SALE-02", 2400)  # wax is tax-free
    leaf_ok(
        retail_cli,
        "return-add",
        "RET-01",
        sale="SALE-02",
        product="WAX-01",
        quantity="1",
        reason="wrong wax",
        returned_at=f"{DAY}T16:00",
    )
    leaf_ok(
        retail_cli,
        "stock-adjust",
        product="GLOVE-01",
        delta_units="-1",
        kind="damage",
        reason="torn",
        at=f"{DAY}T17:00",
    )
    leaf_ok(
        retail_cli,
        "stock-count",
        product="SKI-01",
        counted_units="8",
        reason="audit",
        at=f"{DAY}T18:00",
    )
    summary = leaf_answer(retail_cli, 1, "summary", as_of=DAY)
    assert isinstance(summary, dict)
    assert summary["shops_open"] == 1 and summary["sales_completed_on_day"] == 2
    assert summary["gross_cents_on_day"] == 52400 and summary["tax_cents_on_day"] == 4375
    assert summary["total_cents_on_day"] == 56775 and summary["cost_cents_on_day"] == 31000
    assert summary["margin_cents_on_day"] == 21400 and summary["margin_bps_on_day"] == 4084
    assert summary["refunds_cents_on_day"] == 1200
    assert summary["net_total_cents_on_day"] == 55575
    assert summary["units_sold_on_day"] == 3
    assert summary["shrinkage_cents_on_day"] == 31500  # 1500 damage + 30000 count loss
    # Gloves at 4 against reorder point 5 are the one problem.
    assert summary["low_stock_products"] == 1 and summary["attention"] == 1
    assert summary["low_stock"][0]["code"] == "GLOVE-01"
    assert summary["low_stock"][0]["shortfall_units"] == 2
    revenue = leaf_ok(retail_cli, "revenue", by="shop", from_on=DAY, to_on=DAY)
    assert isinstance(revenue, dict)
    row = revenue["rows"][0]
    assert row["group"] == "SUMMIT-SHOP" and row["sales"] == 2 and row["units"] == 3
    assert row["total_cents"] == 56775 and row["margin_cents"] == 21400
    assert row["refunds_cents"] == 1200 and row["net_total_cents"] == 55575
    by_category = leaf_ok(retail_cli, "revenue", by="category")
    assert isinstance(by_category, dict)
    groups = {item["group"]: item for item in by_category["rows"]}
    assert groups["skis"]["total_cents"] == 54375
    assert groups["skis"]["margin_cents"] == 20000 and groups["skis"]["margin_bps"] == 4000
    assert groups["accessories"]["total_cents"] == 2400
    assert groups["accessories"]["net_total_cents"] == 1200
    assert by_category["totals"]["sales"] == 2
    shrinkage = leaf_answer(retail_cli, 1, "shrinkage-report", from_on=DAY, to_on=DAY)
    assert isinstance(shrinkage, dict)
    assert shrinkage["events_total"] == 2 and shrinkage["units_removed_total"] == 2
    assert shrinkage["shrinkage_cents_total"] == 31500
    assert shrinkage["shrinkage_cents_by_kind"]["damage"] == 1500
    assert shrinkage["shrinkage_cents_by_kind"]["count_loss"] == 30000
    quiet = leaf_answer(retail_cli, 0, "shrinkage-report", from_on="2026-01-11")
    assert isinstance(quiet, dict) and quiet["events_total"] == 0


def test_summary_quiet_when_shelf_and_orders_are_fine(retail_cli: Cli) -> None:
    leaf_ok(retail_cli, "stock-adjust", product="GLOVE-01", delta_units="1")
    summary = leaf_answer(retail_cli, 0, "summary", as_of=DAY)
    assert isinstance(summary, dict)
    assert summary["attention"] == 0 and summary["low_stock"] == []
    assert summary["sales_completed_on_day"] == 0
    assert summary["total_cents_on_day"] == 0 and summary["margin_bps_on_day"] == 0
    assert summary["stock_units_total"] == 36  # 10 skis, 6 gloves, 20 wax
    # 10*30000 + 6*1500 + 20*500 at cost.
    assert summary["stock_cost_cents"] == 319000
