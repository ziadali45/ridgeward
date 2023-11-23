"""Commerce discount leakage: give-aways measured against base."""

from commerce_support import area_row, commerce
from conftest import Cli
from retail_support import pay, ring, seed_retail_base, seed_sale
from ticketing_support import seed_ticket_base, sell_pass

JAN = ("--from-on", "2026-01-01", "--to-on", "2026-01-31")


def test_discount_leakage_ticket_and_retail_exact_bps(cli: Cli) -> None:
    seed_ticket_base(cli)
    sell_pass(cli, discount_pct="10")
    seed_retail_base(cli)
    seed_sale(cli, discount_pct="10", discount_reason="patrol staff")
    ring(cli, "SALE-01", "SKI-01")
    pay(cli, "SALE-01", 48938)
    report = commerce(cli, "discount-leakage", *JAN)
    ticket = area_row(report, "ticketing")
    assert ticket["base_cents"] == 8000
    assert ticket["discount_cents"] == 800
    assert ticket["discount_bps"] == 1000
    assert ticket["over_threshold"] is False
    retail = area_row(report, "retail")
    assert retail["base_cents"] == 50000
    assert retail["discount_cents"] == 5000
    assert area_row(report, "lodge")["basis"] == "none"
    totals = report["totals"]
    assert isinstance(totals, dict)
    assert totals["base_cents"] == 58000
    assert totals["discount_cents"] == 5800
    assert totals["discount_bps"] == 1000
    strict = commerce(cli, "discount-leakage", *JAN, "--threshold-bps", "999", expected=1)
    assert strict["attention"] == 2


def test_discount_leakage_threshold_bounds(cli: Cli) -> None:
    assert cli.validation_error("commerce", "discount-leakage", "--threshold-bps", "10001")
    assert cli.validation_error("commerce", "discount-leakage", "--threshold-bps", "-1")
