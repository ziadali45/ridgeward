"""Commerce payment mix: method shares over the recorded ledgers."""

from commerce_support import commerce
from conftest import Cli
from dining_support import paid_steak_tab
from retail_support import completed_sale, seed_retail_base

JAN = ("--from-on", "2026-01-01", "--to-on", "2026-01-31")


def test_payment_mix_card_and_cash_shares(cli: Cli) -> None:
    seed_retail_base(cli)
    completed_sale(cli)
    paid_steak_tab(cli, "cash", base=False)
    report = commerce(cli, "payment-mix", *JAN)
    assert report["coverage"] == ["retail", "dining", "lodge", "banquet"]
    methods = report["methods"]
    assert isinstance(methods, list)
    assert methods[0] == {
        "method": "card",
        "payments": 1,
        "cents": 54375,
        "share_bps": 9225,
        "average_cents": 54375,
    }
    assert methods[1]["method"] == "cash"
    assert methods[1]["cents"] == 4568
    totals = report["totals"]
    assert isinstance(totals, dict)
    assert totals == {"payments": 2, "cents": 58943, "cash_bps": 775}
    cashy = commerce(cli, "payment-mix", *JAN, "--cash-threshold-bps", "774", expected=1)
    assert cashy["attention"] == 1
