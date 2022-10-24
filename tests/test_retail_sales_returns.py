"""Retail sales and returns: exact money, earned completion, refunds.

Discount before tax, both half up per line; completion only
when payments cover the total; refunds as exact cumulative
pro-rata shares of the line total, window and all.
"""

from __future__ import annotations

from conftest import Cli
from retail_support import (
    DAY,
    completed_sale,
    leaf_error,
    leaf_ok,
    pay,
    ring,
    seed_product,
    seed_sale,
    seed_shop,
)


def test_sale_money_discount_tax_and_earned_completion(retail_cli: Cli) -> None:
    seed_sale(retail_cli, discount_pct="10")
    ski_line = ring(retail_cli, "SALE-01", "SKI-01")
    assert isinstance(ski_line, dict)
    # 50000 less 10 percent is 45000; tax 45000*875/10000 = 3937.5 -> 3938.
    assert ski_line["gross_cents"] == 50000 and ski_line["discount_cents"] == 5000
    assert ski_line["tax_cents"] == 3938 and ski_line["total_cents"] == 48938
    assert ski_line["margin_cents"] == 15000 and ski_line["stock_units"] == 9
    glove_line = ring(retail_cli, "SALE-01", "GLOVE-01", 3)
    assert isinstance(glove_line, dict)
    # 9999 less 1000 discount (999.9 half up) is 8999; tax 787.4125 -> 787.
    assert glove_line["discount_cents"] == 1000 and glove_line["tax_cents"] == 787
    assert glove_line["total_cents"] == 9786 and glove_line["stock_units"] == 2
    sale = leaf_ok(retail_cli, "sale-show", "SALE-01")
    assert isinstance(sale, dict)
    assert sale["gross_cents"] == 59999 and sale["discount_cents"] == 6000
    assert sale["taxable_cents"] == 53999 and sale["tax_cents"] == 4725
    assert sale["total_cents"] == 58724 and sale["balance_cents"] == 58724
    assert sale["cost_cents"] == 34500 and sale["margin_cents"] == 19499
    assert sale["margin_bps"] == 3611  # 19499*10000/53999 = 3610.9, half up
    # Partial payment does not complete; card cannot overpay the balance.
    partial = pay(retail_cli, "SALE-01", 10000)
    assert isinstance(partial, dict)
    assert partial["status"] == "open" and partial["balance_cents"] == 48724
    leaf_error(
        retail_cli,
        "payment_exceeds_balance",
        "sale-pay",
        "SALE-01",
        amount_cents="48725",
        method="card",
    )
    # Cash overpays and the change is recorded, never absorbed.
    done = pay(retail_cli, "SALE-01", 49000, method="cash")
    assert isinstance(done, dict)
    assert done["status"] == "completed" and done["paid_cents"] == 59000
    assert done["change_cents"] == 276 and done["balance_cents"] == 0
    assert done["completed_at"] == f"{DAY}T10:10:00"
    receipt = leaf_ok(retail_cli, "sale-show", "SALE-01")["receipt"]
    assert receipt["total_cents"] == 58724 and receipt["change_cents"] == 276
    assert receipt["discount_pct"] == 10 and receipt["customer_name"] == "Ana Rey"
    # A completed sale takes no more lines or payments.
    leaf_error(retail_cli, "sale_not_open", "sale-line-add", sale="SALE-01", product="WAX-01")
    leaf_error(retail_cli, "sale_not_open", "sale-pay", "SALE-01", amount_cents="1")


def test_sale_guards_discount_cap_stock_and_void(retail_cli: Cli) -> None:
    seed_shop(retail_cli, "ANNEX", kind="souvenir")
    leaf_error(retail_cli, "shop_not_open", "sale-add", "SALE-X", shop="ANNEX")
    leaf_error(
        retail_cli,
        "out_of_range",
        "sale-add",
        "SALE-X",
        exit_code=2,
        shop="SUMMIT-SHOP",
        discount_pct="51",
        discount_reason="boss said",
    )
    leaf_error(
        retail_cli,
        "reason_required",
        "sale-add",
        "SALE-X",
        exit_code=2,
        shop="SUMMIT-SHOP",
        discount_pct="20",
    )
    seed_sale(retail_cli, "SALE-02", discount_pct="20", discount_reason="patrol staff")
    leaf_error(retail_cli, "sale_empty", "sale-pay", "SALE-02", amount_cents="100")
    # Stock never goes negative: 5 gloves cannot fill a line of 6.
    leaf_error(
        retail_cli,
        "insufficient_stock",
        "sale-line-add",
        sale="SALE-02",
        product="GLOVE-01",
        quantity="6",
    )
    seed_product(retail_cli, "ANNEX-01", shop="ANNEX", category="souvenirs", price_cents="900")
    leaf_error(
        retail_cli, "product_wrong_shop", "sale-line-add", sale="SALE-02", product="ANNEX-01"
    )
    ring(retail_cli, "SALE-02", "WAX-01", 2)
    merged = ring(retail_cli, "SALE-02", "WAX-01", 3)
    assert isinstance(merged, dict) and merged["quantity"] == 5
    assert merged["stock_units"] == 15
    # A void needs a reason, then puts every unit back.
    leaf_error(retail_cli, "reason_required", "sale-void", "SALE-02", exit_code=2)
    voided = leaf_ok(retail_cli, "sale-void", "SALE-02", reason="wrong size")
    assert isinstance(voided, dict)
    assert voided["status"] == "voided" and voided["void_reason"] == "wrong size"
    wax = leaf_ok(retail_cli, "product-list", search="WAX-01")[0]
    assert wax["stock_units"] == 20
    # Once money has landed a sale cannot void.
    seed_sale(retail_cli, "SALE-03")
    ring(retail_cli, "SALE-03", "WAX-01")
    pay(retail_cli, "SALE-03", 100)
    leaf_error(retail_cli, "sale_has_payments", "sale-void", "SALE-03", reason="oops")
    leaf_error(retail_cli, "payment_too_small", "sale-pay", "SALE-03", amount_cents="0")
    # Closing the shop over the open sale is refused.
    leaf_error(retail_cli, "shop_has_open_sales", "shop-update", "SUMMIT-SHOP", status="closed")


def test_zero_total_sale_settles_on_zero_payment(retail_cli: Cli) -> None:
    seed_product(retail_cli, "STICKER-01", category="souvenirs", price_cents="0", cost_cents="10")
    seed_sale(retail_cli)
    ring(retail_cli, "SALE-01", "STICKER-01", 2)
    done = pay(retail_cli, "SALE-01", 0, method="cash")
    assert isinstance(done, dict)
    assert done["status"] == "completed" and done["total_cents"] == 0
    assert done["margin_cents"] == -20  # two stickers at 10 cents cost


def test_returns_refund_exact_cumulative_shares(retail_cli: Cli) -> None:
    seed_sale(retail_cli)
    ring(retail_cli, "SALE-01", "GLOVE-01", 3)
    # 9999 gross, tax 874.9125 -> 875, total 10874 over three units.
    done = pay(retail_cli, "SALE-01", 10874)
    assert isinstance(done, dict) and done["total_cents"] == 10874
    first = leaf_ok(
        retail_cli,
        "return-add",
        "RET-01",
        sale="SALE-01",
        product="GLOVE-01",
        quantity="1",
        reason="too small",
        returned_at="2026-02-09T10:00",
    )
    assert isinstance(first, dict)
    assert first["refund_cents"] == 3625  # 10874/3 = 3624.67, half up
    assert first["net_cents"] == 3625 and first["days_since_sale"] == 30
    assert first["window_days_remaining"] == 0 and first["stock_units"] == 3
    second = leaf_ok(
        retail_cli,
        "return-add",
        "RET-02",
        sale="SALE-01",
        product="GLOVE-01",
        quantity="1",
        condition="damaged",
        reason="torn seam",
        returned_at="2026-02-09T11:00",
    )
    assert isinstance(second, dict)
    # Cumulative 7249.33 -> 7249, less 3625 already refunded.
    assert second["refund_cents"] == 3624 and second["stock_units"] == 3
    third = leaf_ok(
        retail_cli,
        "return-add",
        "RET-03",
        sale="SALE-01",
        product="GLOVE-01",
        quantity="1",
        reason="changed mind",
        returned_at="2026-02-09T12:00",
    )
    assert isinstance(third, dict) and third["refund_cents"] == 3625
    sale = leaf_ok(retail_cli, "sale-show", "SALE-01")
    assert isinstance(sale, dict)
    assert sale["refunded_cents"] == 10874 and sale["net_total_cents"] == 0
    assert sale["returns_count"] == 3
    leaf_error(
        retail_cli,
        "return_exceeds_sold",
        "return-add",
        "RET-04",
        sale="SALE-01",
        product="GLOVE-01",
        quantity="1",
        reason="again",
        returned_at="2026-02-09T13:00",
    )


def test_return_window_and_exchange_netting(retail_cli: Cli) -> None:
    completed_sale(retail_cli)  # skis, 54375 total, completed on DAY
    leaf_error(
        retail_cli,
        "return_window_expired",
        "return-add",
        "RET-LATE",
        sale="SALE-01",
        product="SKI-01",
        quantity="1",
        reason="late",
        returned_at="2026-02-10T10:00",
    )
    leaf_error(
        retail_cli,
        "return_before_sale",
        "return-add",
        "RET-EARLY",
        sale="SALE-01",
        product="SKI-01",
        quantity="1",
        reason="early",
        returned_at="2026-01-09T10:00",
    )
    leaf_error(
        retail_cli,
        "exchange_incomplete",
        "return-add",
        "RET-HALF",
        sale="SALE-01",
        product="SKI-01",
        quantity="1",
        reason="swap",
        exchange_product="GLOVE-01",
    )
    exchange = leaf_ok(
        retail_cli,
        "return-add",
        "RET-01",
        sale="SALE-01",
        product="SKI-01",
        quantity="1",
        reason="swap for gloves",
        exchange_product="GLOVE-01",
        exchange_quantity="2",
        returned_at=f"{DAY}T15:00",
    )
    assert isinstance(exchange, dict)
    # Refund 54375; two gloves 6666 + tax 583 = 7249; net back 47126.
    assert exchange["refund_cents"] == 54375 and exchange["exchange_cents"] == 7249
    assert exchange["net_cents"] == 47126 and exchange["stock_units"] == 10
    glove = leaf_ok(retail_cli, "product-list", search="GLOVE-01")[0]
    assert glove["stock_units"] == 3
    # An open sale takes no returns.
    seed_sale(retail_cli, "SALE-02")
    ring(retail_cli, "SALE-02", "WAX-01")
    leaf_error(
        retail_cli,
        "sale_not_completed",
        "return-add",
        "RET-02",
        sale="SALE-02",
        product="WAX-01",
        quantity="1",
        reason="nope",
    )
