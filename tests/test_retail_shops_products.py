"""Retail shops and products: earned opening, margins, low stock."""

from __future__ import annotations

from conftest import Cli, flags, seed_zone
from retail_support import (
    retail_answer,
    retail_error,
    retail_ok,
    seed_product,
    seed_retail_base,
    seed_shop,
)


def test_shop_opening_is_earned_by_stocked_shelf(cli: Cli) -> None:
    seed_zone(cli, "BASE-01", kind="building")
    # Registering straight to open is refused: no shelf exists yet.
    retail_error(
        cli,
        "shop_no_stocked_products",
        "shop-add",
        "EMPTY",
        *flags(name="Empty", kind="souvenir", zone="BASE-01", status="open"),
    )
    shop = seed_shop(cli)
    assert isinstance(shop, dict)
    assert shop["status"] == "closed" and shop["products_count"] == 0
    retail_error(cli, "shop_no_stocked_products", "shop-update", "SUMMIT-SHOP", "--status", "open")
    # A stocked but discontinued product does not earn opening.
    seed_product(cli, "OLD-01", status="discontinued")
    retail_error(cli, "shop_no_stocked_products", "shop-update", "SUMMIT-SHOP", "--status", "open")
    # Neither does an active product with nothing on the shelf.
    seed_product(cli, "SKI-01", stock_units="0")
    retail_error(cli, "shop_no_stocked_products", "shop-update", "SUMMIT-SHOP", "--status", "open")
    cli.ok("retail", "stock-adjust", *flags(product="SKI-01", delta_units="3"))
    opened = retail_ok(cli, "shop-update", "SUMMIT-SHOP", "--status", "open")
    assert isinstance(opened, dict)
    assert opened["status"] == "open" and opened["stocked_products"] == 1
    assert opened["stock_units_total"] == 13  # 10 discontinued + 3 received
    # Discontinuing the last stocked product of the open shop refuses.
    retail_error(
        cli, "shop_last_stocked_product", "product-update", "SKI-01", "--status", "discontinued"
    )
    seed_product(cli, "BOOT-01", category="boots")
    updated = retail_ok(cli, "product-update", "SKI-01", "--status", "discontinued")
    assert isinstance(updated, dict) and updated["status"] == "discontinued"


def test_product_margins_and_low_stock_are_exact(cli: Cli) -> None:
    seed_retail_base(cli)
    products = retail_ok(cli, "product-list", "--shop", "SUMMIT-SHOP")
    assert isinstance(products, list)
    by_code = {row["code"]: row for row in products}
    ski = by_code["SKI-01"]
    assert ski["unit_margin_cents"] == 20000
    assert ski["margin_bps"] == 4000  # 20000 of 50000, exact
    assert ski["stock_value_cents"] == 500000 and ski["stock_cost_cents"] == 300000
    assert ski["low_stock"] is False and ski["shortfall_units"] == 0
    glove = by_code["GLOVE-01"]
    # Stock 5 at reorder point 5 is low; one unit gets back above it.
    assert glove["low_stock"] is True and glove["shortfall_units"] == 1
    assert glove["unit_margin_cents"] == 1833
    assert glove["margin_bps"] == 5500  # 1833*10000/3333 = 5499.55, half up
    low = retail_answer(cli, 1, "product-list", "--low-only")
    assert isinstance(low, list) and [row["code"] for row in low] == ["GLOVE-01"]
    # Receiving one pair clears the low flag and the exit code.
    cli.ok("retail", "stock-adjust", *flags(product="GLOVE-01", delta_units="1"))
    assert retail_answer(cli, 0, "product-list", "--low-only") == []
    # Repricing moves margin exactly; stock is not editable here.
    repriced = retail_ok(cli, "product-update", "WAX-01", "--price-cents", "999")
    assert isinstance(repriced, dict)
    assert repriced["unit_margin_cents"] == 499
    assert repriced["margin_bps"] == 4995  # 499*10000/999 = 4994.99, half up
    assert repriced["stock_units"] == 20


def test_shop_and_product_registers_refuse_bad_input(cli: Cli) -> None:
    seed_retail_base(cli)
    retail_error(
        cli,
        "duplicate_shop_code",
        "shop-add",
        "SUMMIT-SHOP",
        *flags(name="Again", kind="ski_shop", zone="BASE-01"),
    )
    retail_error(
        cli,
        "duplicate_product_code",
        "product-add",
        "SKI-01",
        *flags(shop="SUMMIT-SHOP", name="Again", category="skis", price_cents="1"),
    )
    retail_error(cli, "shop_not_found", "shop-show", "NOPE-01")
    retail_error(
        cli,
        "product_not_found",
        "stock-count",
        *flags(product="NOPE-01", counted_units="1"),
    )
    # Out-of-range money is a validation refusal (exit 2), not a clamp.
    retail_error(
        cli,
        "out_of_range",
        "product-add",
        "BIG-01",
        *flags(shop="SUMMIT-SHOP", name="Big", category="skis", price_cents="5000001"),
        exit_code=2,
    )
    retail_error(cli, "no_changes", "shop-update", "SUMMIT-SHOP", "--status", "open", exit_code=2)
    shown = retail_ok(cli, "shop-show", "SUMMIT-SHOP")
    assert isinstance(shown, dict)
    assert shown["zone_code"] == "BASE-01" and shown["kind"] == "ski_shop"
    assert [row["code"] for row in shown["low_stock"]] == ["GLOVE-01"]
    assert shown["open_sales"] == 0 and shown["open_orders"] == 0
    shops = retail_ok(cli, "shop-list", "--status", "open", "--kind", "ski_shop")
    assert isinstance(shops, list) and [row["code"] for row in shops] == ["SUMMIT-SHOP"]
    assert retail_ok(cli, "shop-list", "--status", "seasonal") == []
