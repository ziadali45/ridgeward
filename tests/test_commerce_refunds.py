"""Commerce refund ageing: buckets foot to refunds actually paid."""

from commerce_support import area_row, commerce
from conftest import Cli
from retail_support import leaf_ok, pay, ring, seed_retail_base, seed_sale
from ticketing_support import seed_ticket_base, sell_pass


def test_refund_ageing_buckets_ticket_and_retail_refunds(cli: Cli) -> None:
    seed_ticket_base(cli)
    sell_pass(cli, product="MULTI5")
    cli.ok("ticket", "refund", "PASS-01", "--on", "2026-01-06", "--reason", "No trip")
    seed_retail_base(cli)
    seed_sale(cli)
    ring(cli, "SALE-01", "GLOVE-01", 3)
    pay(cli, "SALE-01", 10874)
    leaf_ok(
        cli,
        "return-add",
        "RET-01",
        sale="SALE-01",
        product="GLOVE-01",
        quantity="1",
        reason="too small",
        returned_at="2026-02-09T10:00",
    )
    report = commerce(cli, "refund-ageing", "--as-of", "2026-02-16", expected=0)
    ticket = area_row(report, "ticketing")
    assert ticket["refunds"] == 1
    assert ticket["refund_cents"] == 30000
    assert ticket["oldest_days"] == 41
    assert ticket["buckets"] == [
        {"bucket": "0_7", "count": 0, "cents": 0},
        {"bucket": "8_30", "count": 0, "cents": 0},
        {"bucket": "31_90", "count": 1, "cents": 30000},
        {"bucket": "91_plus", "count": 0, "cents": 0},
    ]
    retail = area_row(report, "retail")
    assert retail["refund_cents"] == 3625
    assert retail["oldest_days"] == 7
    assert area_row(report, "dining")["basis"] == "none"
    totals = report["totals"]
    assert isinstance(totals, dict)
    assert totals["refunds"] == 2
    assert totals["refund_cents"] == 33625
    aged = commerce(cli, "refund-ageing", "--as-of", "2026-05-01", expected=1)
    assert aged["attention"] == 1
    assert area_row(aged, "ticketing")["oldest_days"] == 115
