"""Commerce summary: one answer, attention summed."""

from banquet_support import seed_banquet_base, seed_booking
from commerce_support import commerce
from conftest import Cli
from ticketing_support import seed_ticket_base, sell_pass


def test_summary_january_net_and_banquet_shortfall(cli: Cli) -> None:
    seed_ticket_base(cli)
    sell_pass(cli)
    seed_banquet_base(cli)
    seed_booking(cli)
    report = commerce(cli, "summary", "--as-of", "2026-01-01", expected=1)
    assert report["from_on"] == "2026-01-01"
    assert report["to_on"] == "2026-01-31"
    assert report["net_cents"] == 8000
    assert report["deposit_shortfall_cents"] == 435936
    assert report["deposit_attention"] == 1
    assert report["pipeline_total_cents"] == 0
    assert report["attention"] >= 1
    areas = report["areas"]
    assert isinstance(areas, list) and len(areas) == 12
