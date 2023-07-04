"""Commerce reconciliation: areas foot exactly on their own bases."""

import pytest

from commerce_support import area_row, commerce
from conftest import Cli
from retail_support import completed_sale, seed_retail_base
from ticketing_support import seed_ticket_base, sell_pass

JAN = ("--from-on", "2026-01-01", "--to-on", "2026-01-31")


def test_reconciliation_foots_across_ticketing_and_retail(cli: Cli) -> None:
    seed_ticket_base(cli)
    sell_pass(cli)
    seed_retail_base(cli)
    completed_sale(cli)
    report = commerce(cli, "reconciliation", *JAN)
    assert report["from_on"] == "2026-01-01"
    assert report["attention"] == 0
    rows = report["rows"]
    assert isinstance(rows, list) and len(rows) == 12
    ticket = area_row(report, "ticketing")
    assert ticket == {
        "area": "ticketing",
        "basis": "sold_on",
        "transactions": 1,
        "stated_cents": 8000,
        "refund_cents": 0,
        "other_cents": 0,
        "net_cents": 8000,
        "refund_bps": 0,
        "share_bps": 1283,
    }
    retail = area_row(report, "retail")
    assert retail["stated_cents"] == 54375
    assert retail["net_cents"] == 54375
    assert retail["share_bps"] == 8717
    assert area_row(report, "lodge")["net_cents"] == 0
    assert area_row(report, "rentals")["basis"] == "returned_at"
    assert report["totals"] == {
        "transactions": 2,
        "stated_cents": 62375,
        "refund_cents": 0,
        "other_cents": 0,
        "net_cents": 62375,
        "refund_bps": 0,
    }


def test_reconciliation_area_filter_and_empty_window(cli: Cli) -> None:
    seed_ticket_base(cli)
    sell_pass(cli)
    only = commerce(cli, "reconciliation", *JAN, "--area", "ticketing")
    only_rows = only["rows"]
    assert isinstance(only_rows, list) and len(only_rows) == 1
    assert only["totals"]["net_cents"] == 8000  # type: ignore[index]
    february = commerce(
        cli, "reconciliation", "--from-on", "2026-02-01", "--to-on", "2026-02-28"
    )
    assert february["totals"]["net_cents"] == 0  # type: ignore[index]
    assert area_row(february, "ticketing")["share_bps"] == 0


def test_reconciliation_refuses_bad_area_and_reversed_window(cli: Cli) -> None:
    with pytest.raises(SystemExit):
        cli.run("commerce", "reconciliation", "--area", "giftshop")
    reversed_code = cli.validation_error(
        "commerce", "reconciliation", "--from-on", "2026-02-01", "--to-on", "2026-01-01"
    )
    assert reversed_code == "invalid_interval"
