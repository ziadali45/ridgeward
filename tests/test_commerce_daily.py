"""Commerce daily series: zero days stated, weekends split out."""

from commerce_support import commerce
from conftest import Cli
from retail_support import completed_sale, seed_retail_base
from ticketing_support import seed_ticket_base, sell_pass


def test_daily_series_january_ticket_and_retail(cli: Cli) -> None:
    seed_ticket_base(cli)
    sell_pass(cli)
    seed_retail_base(cli)
    completed_sale(cli)
    report = commerce(
        cli, "daily-series", "--from-on", "2026-01-01", "--to-on", "2026-01-31"
    )
    rows = report["rows"]
    assert isinstance(rows, list) and len(rows) == 31
    by_date = {row["date"]: row for row in rows if isinstance(row, dict)}
    assert by_date["2026-01-05"]["net_cents"] == 8000
    assert by_date["2026-01-05"]["areas"]["ticketing"] == 8000
    assert by_date["2026-01-10"]["net_cents"] == 54375
    assert by_date["2026-01-01"]["net_cents"] == 0
    totals = report["totals"]
    assert isinstance(totals, dict)
    assert totals["days"] == 31
    assert totals["net_cents"] == 62375
    assert totals["average_day_cents"] == 2012
    assert totals["weekend_net_cents"] == 54375
    assert totals["weekday_net_cents"] == 8000
    assert totals["best_day"] == "2026-01-10"
    assert totals["worst_day"] == "2026-01-01"
    assert report["attention"] == 0


def test_daily_series_window_cap(cli: Cli) -> None:
    code = cli.validation_error(
        "commerce", "daily-series", "--from-on", "2024-01-01", "--to-on", "2026-12-31"
    )
    assert code == "window_too_wide"
