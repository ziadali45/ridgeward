"""Shared seed builders for the retail test suites.

The base mountain has one building zone and the Summit Shop,
opened once its shelf carries skis, gloves, and wax. Prices are
exact cents chosen so sale arithmetic is checkable by hand:
skis 50000 at cost 30000, gloves 3333 at cost 1500 (stock 5 at
a reorder point of 5, so low by exactly one unit of shortfall),
wax 1200 tax-free at cost 500.
"""

from __future__ import annotations

from conftest import Cli, answer, flag_values, flags, seed_zone

DAY = "2026-01-10"


def _seed(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    return cli.ok("retail", leaf, code, *flags(**{**defaults, **overrides}))


def seed_shop(cli: Cli, code: str = "SUMMIT-SHOP", **overrides: str | None) -> object:
    defaults = {"name": f"Shop {code}", "kind": "ski_shop", "zone": "BASE-01"}
    return _seed(cli, "shop-add", code, defaults, overrides)


def seed_product(cli: Cli, code: str = "SKI-01", **overrides: str | None) -> object:
    defaults = flag_values(
        shop="SUMMIT-SHOP",
        name=f"Product {code}",
        category="skis",
        price_cents="50000",
        cost_cents="30000",
        stock_units="10",
        reorder_point="2",
    )
    return _seed(cli, "product-add", code, defaults, overrides)


def seed_retail_base(cli: Cli) -> None:
    """Zone plus Summit Shop open with skis, gloves, and wax."""
    seed_zone(cli, "BASE-01", kind="building")
    seed_shop(cli, name="Summit Shop")
    seed_product(cli, name="Summit Skis")
    seed_product(
        cli,
        "GLOVE-01",
        name="Summit Gloves",
        category="accessories",
        price_cents="3333",
        cost_cents="1500",
        stock_units="5",
        reorder_point="5",
    )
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


def seed_sale(cli: Cli, code: str = "SALE-01", **overrides: str | None) -> object:
    defaults = flag_values(shop="SUMMIT-SHOP", customer="Ana Rey", opened_at=f"{DAY}T10:00")
    return _seed(cli, "sale-add", code, defaults, overrides)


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


def leaf_ok(cli: Cli, leaf: str, code: str | None = None, **overrides: str) -> object:
    """One retail leaf with flag overrides, optionally against a code."""
    args = (code,) if code else ()
    return cli.ok("retail", leaf, *args, *flags(**overrides))


def leaf_error(
    cli: Cli,
    expected: str,
    leaf: str,
    code: str | None = None,
    *,
    exit_code: int = 1,
    **overrides: str,
) -> None:
    """One retail leaf with flag overrides must fail with this code."""
    args = (code,) if code else ()
    assert cli.error("retail", leaf, *args, *flags(**overrides), exit_code=exit_code) == expected


def leaf_answer(
    cli: Cli, expected: int, leaf: str, code: str | None = None, **overrides: str | bool
) -> object:
    """One retail leaf whose exit code is part of the answer."""
    args = (code,) if code else ()
    return answer(cli, expected, "retail", leaf, *args, *flags(**overrides))
