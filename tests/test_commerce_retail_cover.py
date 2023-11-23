"""Commerce retail stock cover: shelf weeks at the selling rate."""

from commerce_support import commerce, group_row
from conftest import Cli
from retail_support import completed_sale, seed_retail_base


def test_retail_stock_cover_after_one_ski_sale(cli: Cli) -> None:
    seed_retail_base(cli)
    completed_sale(cli)
    report = commerce(
        cli,
        "retail-stock-cover",
        "--from-on",
        "2026-01-01",
        "--to-on",
        "2026-01-31",
        expected=1,
    )
    shop = group_row(report, "SUMMIT-SHOP")
    assert shop["products"] == 3
    assert shop["stock_units"] == 34
    assert shop["stock_cost_cents"] == 287500
    assert shop["units_sold"] == 1
    assert shop["weeks_cover_x10"] == 1506
    assert shop["margin_bps"] == 4000
    assert shop["dead_products"] == 2
    assert shop["dead_units"] == 25
    assert shop["dead_cost_cents"] == 17500
    assert shop["low_stock_products"] == 1
    assert report["attention"] == 1
