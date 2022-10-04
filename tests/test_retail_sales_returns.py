"""Retail sales and returns: exact money, earned completion, refunds."""

from __future__ import annotations

from conftest import Cli, flags
from retail_support import (
    DAY,
    completed_sale,
    pay,
    retail_error,
    retail_ok,
    ring,
    seed_product,
    seed_retail_base,
    seed_sale,
    seed_shop,
)


def test_sale_money_discount_tax_and_earned_completion(cli: Cli) -> None:
    seed_retail_base(cli)
    seed_sale(cli, discount_pct="10")
    ski_line = ring(cli, "SALE-01", "SKI-01")
    assert isinstance(ski_line, dict)
    # 50000 less 10 percent is 45000; tax 45000*875/10000 = 3937.5 -> 3938.
    assert ski_line["gross_cents"] == 50000 and ski_line["discount_cents"] == 5000
    assert ski_line["tax_cents"] == 3938 and ski_line["total_cents"] == 48938
    assert ski_line["margin_cents"] == 15000 and ski_line["stock_units"] == 9
    glove_line = ring(cli, "SALE-01", "GLOVE-01", 3)
    assert isinstance(glove_line, dict)
    # 9999 less 1000 discount (999.9 half up) is 8999; tax 787.4125 -> 787.
    assert glove_line["discount_cents"] == 1000 and glove_line["tax_cents"] == 787
    assert glove_line["total_cents"] == 9786 and glove_line["stock_units"] == 2
    sale = retail_ok(cli, "sale-show", "SALE-01")
    assert isinstance(sale, dict)
    assert sale["gross_cents"] == 59999 and sale["discount_cents"] == 6000
    assert sale["taxable_cents"] == 53999 and sale["tax_cents"] == 4725
    assert sale["total_cents"] == 58724 and sale["balance_cents"] == 58724
    assert sale["cost_cents"] == 34500 and sale["margin_cents"] == 19499
    assert sale["margin_bps"] == 3611  # 19499*10000/53999 = 3610.9, half up
    # Partial payment does not complete; card cannot overpay the balance.
    partial = pay(cli, "SALE-01", 10000)
    assert isinstance(partial, dict)
    assert partial["status"] == "open" and partial["balance_cents"] == 48724
    retail_error(
        cli,
        "payment_exceeds_balance",
        "sale-pay",
        "SALE-01",
        *flags(amount_cents="48725", method="card"),
    )
    # Cash overpays and the change is recorded, never absorbed.
    done = pay(cli, "SALE-01", 49000, method="cash")
    assert isinstance(done, dict)
    assert done["status"] == "completed" and done["paid_cents"] == 59000
    assert done["change_cents"] == 276 and done["balance_cents"] == 0
    assert done["completed_at"] == f"{DAY}T10:10:00"
    receipt = retail_ok(cli, "sale-show", "SALE-01")["receipt"]
    assert receipt["total_cents"] == 58724 and receipt["change_cents"] == 276
    assert receipt["discount_pct"] == 10 and receipt["customer_name"] == "Ana Rey"
    # A completed sale takes no more lines or payments.
    retail_error(cli, "sale_not_open", "sale-line-add", *flags(sale="SALE-01", product="WAX-01"))
    retail_error(cli, "sale_not_open", "sale-pay", "SALE-01", "--amount-cents", "1")


def test_sale_guards_discount_cap_stock_and_void(cli: Cli) -> None:
    seed_retail_base(cli)
    seed_shop(cli, "ANNEX", kind="souvenir")
    retail_error(cli, "shop_not_open", "sale-add", "SALE-X", *flags(shop="ANNEX"))
    retail_error(
        cli,
        "out_of_range",
        "sale-add",
        "SALE-X",
        *flags(shop="SUMMIT-SHOP", discount_pct="51", discount_reason="boss said"),
        exit_code=2,
    )
    retail_error(
        cli,
        "reason_required",
        "sale-add",
        "SALE-X",
        *flags(shop="SUMMIT-SHOP", discount_pct="20"),
        exit_code=2,
    )
    seed_sale(cli, "SALE-02", discount_pct="20", discount_reason="patrol staff")
    retail_error(cli, "sale_empty", "sale-pay", "SALE-02", "--amount-cents", "100")
    # Stock never goes negative: 5 gloves cannot fill a line of 6.
    retail_error(
        cli,
        "insufficient_stock",
        "sale-line-add",
        *flags(sale="SALE-02", product="GLOVE-01", quantity="6"),
    )
    seed_product(cli, "ANNEX-01", shop="ANNEX", category="souvenirs", price_cents="900")
    retail_error(
        cli,
        "product_wrong_shop",
        "sale-line-add",
        *flags(sale="SALE-02", product="ANNEX-01"),
    )
    ring(cli, "SALE-02", "WAX-01", 2)
    merged = ring(cli, "SALE-02", "WAX-01", 3)
    assert isinstance(merged, dict) and merged["quantity"] == 5
    assert merged["stock_units"] == 15
    # A void needs a reason, then puts every unit back.
    retail_error(cli, "reason_required", "sale-void", "SALE-02", exit_code=2)
    voided = retail_ok(cli, "sale-void", "SALE-02", "--reason", "wrong size")
    assert isinstance(voided, dict)
    assert voided["status"] == "voided" and voided["void_reason"] == "wrong size"
    wax = retail_ok(cli, "product-list", "--search", "WAX-01")[0]
    assert wax["stock_units"] == 20
    # Once money has landed a sale cannot void.
    seed_sale(cli, "SALE-03")
    ring(cli, "SALE-03", "WAX-01")
    pay(cli, "SALE-03", 100)
    retail_error(cli, "sale_has_payments", "sale-void", "SALE-03", "--reason", "oops")
    retail_error(cli, "payment_too_small", "sale-pay", "SALE-03", "--amount-cents", "0")
    # Closing the shop over the open sale is refused.
    retail_error(cli, "shop_has_open_sales", "shop-update", "SUMMIT-SHOP", "--status", "closed")


def test_zero_total_sale_settles_on_zero_payment(cli: Cli) -> None:
    seed_retail_base(cli)
    seed_product(cli, "STICKER-01", category="souvenirs", price_cents="0", cost_cents="10")
    seed_sale(cli)
    ring(cli, "SALE-01", "STICKER-01", 2)
    done = pay(cli, "SALE-01", 0, method="cash")
    assert isinstance(done, dict)
    assert done["status"] == "completed" and done["total_cents"] == 0
    assert done["margin_cents"] == -20  # two stickers at 10 cents cost


def test_returns_refund_exact_cumulative_shares(cli: Cli) -> None:
    seed_retail_base(cli)
    seed_sale(cli)
    ring(cli, "SALE-01", "GLOVE-01", 3)
    # 9999 gross, tax 874.9125 -> 875, total 10874 over three units.
    done = pay(cli, "SALE-01", 10874)
    assert isinstance(done, dict) and done["total_cents"] == 10874
    first = retail_ok(
        cli,
        "return-add",
        "RET-01",
        *flags(
            sale="SALE-01",
            product="GLOVE-01",
            quantity="1",
            reason="too small",
            returned_at="2026-02-09T10:00",  # exactly 30 days after completion
        ),
    )
    assert isinstance(first, dict)
    assert first["refund_cents"] == 3625  # 10874/3 = 3624.67, half up
    assert first["net_cents"] == 3625 and first["days_since_sale"] == 30
    assert first["window_days_remaining"] == 0 and first["stock_units"] == 3
    second = retail_ok(
        cli,
        "return-add",
        "RET-02",
        *flags(
            sale="SALE-01",
            product="GLOVE-01",
            quantity="1",
            condition="damaged",
            reason="torn seam",
            returned_at="2026-02-09T11:00",
        ),
    )
    assert isinstance(second, dict)
    # Cumulative 7249.33 -> 7249, less 3625 already refunded.
    assert second["refund_cents"] == 3624 and second["stock_units"] == 3
    third = retail_ok(
        cli,
        "return-add",
        "RET-03",
        *flags(
            sale="SALE-01",
            product="GLOVE-01",
            quantity="1",
            reason="changed mind",
            returned_at="2026-02-09T12:00",
        ),
    )
    assert isinstance(third, dict) and third["refund_cents"] == 3625
    sale = retail_ok(cli, "sale-show", "SALE-01")
    assert isinstance(sale, dict)
    assert sale["refunded_cents"] == 10874 and sale["net_total_cents"] == 0
    assert sale["returns_count"] == 3
    retail_error(
        cli,
        "return_exceeds_sold",
        "return-add",
        "RET-04",
        *flags(
            sale="SALE-01",
            product="GLOVE-01",
            quantity="1",
            reason="again",
            returned_at="2026-02-09T13:00",
        ),
    )


def test_return_window_and_exchange_netting(cli: Cli) -> None:
    seed_retail_base(cli)
    completed_sale(cli)  # skis, 54375 total, completed on DAY
    retail_error(
        cli,
        "return_window_expired",
        "return-add",
        "RET-LATE",
        *flags(
            sale="SALE-01",
            product="SKI-01",
            quantity="1",
            reason="late",
            returned_at="2026-02-10T10:00",  # 31 days after completion
        ),
    )
    retail_error(
        cli,
        "return_before_sale",
        "return-add",
        "RET-EARLY",
        *flags(
            sale="SALE-01",
            product="SKI-01",
            quantity="1",
            reason="early",
            returned_at="2026-01-09T10:00",
        ),
    )
    retail_error(
        cli,
        "exchange_incomplete",
        "return-add",
        "RET-HALF",
        *flags(
            sale="SALE-01",
            product="SKI-01",
            quantity="1",
            reason="swap",
            exchange_product="GLOVE-01",
        ),
    )
    exchange = retail_ok(
        cli,
        "return-add",
        "RET-01",
        *flags(
            sale="SALE-01",
            product="SKI-01",
            quantity="1",
            reason="swap for gloves",
            exchange_product="GLOVE-01",
            exchange_quantity="2",
            returned_at=f"{DAY}T15:00",
        ),
    )
    assert isinstance(exchange, dict)
    # Refund 54375; two gloves 6666 + tax 583 = 7249; net back 47126.
    assert exchange["refund_cents"] == 54375 and exchange["exchange_cents"] == 7249
    assert exchange["net_cents"] == 47126 and exchange["stock_units"] == 10
    glove = retail_ok(cli, "product-list", "--search", "GLOVE-01")[0]
    assert glove["stock_units"] == 3
    # An open sale takes no returns.
    seed_sale(cli, "SALE-02")
    ring(cli, "SALE-02", "WAX-01")
    retail_error(
        cli,
        "sale_not_completed",
        "return-add",
        "RET-02",
        *flags(sale="SALE-02", product="WAX-01", quantity="1", reason="nope"),
    )
