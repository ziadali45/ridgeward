"""Commerce ticket yield: channel economics and scan acceptance."""

from commerce_support import commerce, group_row
from conftest import Cli
from ticketing_support import scan_pass, seed_ticket_base, sell_pass

JAN = ("--from-on", "2026-01-01", "--to-on", "2026-01-31")


def test_ticket_yield_window_discount_and_scan(cli: Cli) -> None:
    seed_ticket_base(cli)
    sell_pass(cli, discount_pct="10")
    scan_pass(cli, at="2026-01-10T09:00")
    report = commerce(cli, "ticket-yield", *JAN)
    window = group_row(report, "window")
    assert window["sales"] == 1
    assert window["list_price_cents"] == 8000
    assert window["discount_bps"] == 1000
    assert window["paid_cents"] == 7200
    assert window["net_cents"] == 7200
    assert window["net_per_sale_cents"] == 7200
    assert window["yield_bps"] == 9000
    totals = report["totals"]
    assert isinstance(totals, dict)
    assert totals["scans"] == 1
    assert totals["accepted"] == 1
    assert totals["acceptance_bps"] == 10000
    assert totals["net_per_scan_cents"] == 7200
    by_product = commerce(cli, "ticket-yield", "--by", "product", *JAN)
    assert group_row(by_product, "DAY-ADULT")["sales"] == 1
