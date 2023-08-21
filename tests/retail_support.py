"""Shared seed builders for the retail test suites.

The base mountain has one building zone and the Summit Shop,
opened once its shelf carries skis, gloves, and wax. Prices are
exact cents chosen so sale arithmetic is checkable by hand:
skis 50000 at cost 30000, gloves 3333 at cost 1500 (stock 5 at
a reorder point of 5, so low by exactly one unit of shortfall),
wax 1200 tax-free at cost 500.
"""

from cli_support import validation_error
from conftest import Cli, coded_seed, flags, leaf_helpers, seed_zone

DAY = "2026-01-10"


def _seed(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    return cli.ok("retail", leaf, code, *flags(**{**defaults, **overrides}))


seed_shop = coded_seed(
    "retail",
    "shop-add",
    "SUMMIT-SHOP",
    name="Shop {code}",
    kind="ski_shop",
    zone="BASE-01",
)


seed_product = coded_seed(
    "retail",
    "product-add",
    "SKI-01",
    shop="SUMMIT-SHOP",
    name="Product {code}",
    category="skis",
    price_cents="50000",
    cost_cents="30000",
    stock_units="10",
    reorder_point="2",
)


def seed_gloves(cli: Cli) -> object:
    """GLOVE-01 at stock 5, reorder 5: low by exactly one shortfall."""
    return seed_product(
        cli,
        "GLOVE-01",
        name="Summit Gloves",
        category="accessories",
        price_cents="3333",
        cost_cents="1500",
        stock_units="5",
        reorder_point="5",
    )


def seed_retail_base(cli: Cli) -> None:
    """Zone plus Summit Shop open with skis, gloves, and wax."""
    seed_zone(cli, "BASE-01", kind="building")
    seed_shop(cli, name="Summit Shop")
    seed_product(cli, name="Summit Skis")
    seed_gloves(cli)
    seed_product(
        cli,
        "WAX-01",
        name="Summit Wax",
        category="accessories",
        price_cents="1200",
        cost_cents="500",
        tax_bps="0",
        stock_units="20",
        reorder_point="3",
    )
    cli.ok("retail", "shop-update", "SUMMIT-SHOP", "--status", "open")


seed_sale = coded_seed(
    "retail",
    "sale-add",
    "SALE-01",
    shop="SUMMIT-SHOP",
    customer="Ana Rey",
    opened_at=f"{DAY}T10:00",
)


def ring(cli: Cli, sale: str, product: str, quantity: int = 1) -> object:
    return cli.ok(
        "retail",
        "sale-line-add",
        *flags(sale=sale, product=product, quantity=str(quantity), at=f"{DAY}T10:05"),
    )


def pay(cli: Cli, sale: str, amount_cents: int, method: str = "card") -> object:
    return cli.ok(
        "retail",
        "sale-pay",
        sale,
        *flags(amount_cents=str(amount_cents), method=method, paid_at=f"{DAY}T10:10"),
    )


def completed_sale(cli: Cli, code: str = "SALE-01", **overrides: str | None) -> object:
    """One pair of skis rung up and paid in full: 50000 + 4375 tax."""
    seed_sale(cli, code, **overrides)
    ring(cli, code, "SKI-01")
    return pay(cli, code, 54375)


seed_return = coded_seed(
    "retail",
    "return-add",
    "RET-01",
    sale="SALE-01",
    product="GLOVE-01",
    quantity="1",
    reason="too small",
    returned_at="2026-02-09T10:00",
)

leaf_ok, leaf_error, leaf_answer = leaf_helpers("retail")
leaf_validation_error = validation_error(leaf_error)
