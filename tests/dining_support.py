"""Shared seed builders for the dining test suites.

The base mountain has one building zone, one lead member, and the
Summit House: a 40-seat restaurant, closed until its dinner menu
carries soup, steak, salad, and cake, then opened. Prices are exact
cents chosen so tab arithmetic lands on whole figures: soup 1200,
steak 4200, salad 1500, cake 900.
"""

from __future__ import annotations

from conftest import Cli, answer, flags, seed_member, seed_zone

DAY = "2026-01-10"


def _seed(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    return cli.ok("dining", leaf, code, *flags(**{**defaults, **overrides}))


def seed_venue(cli: Cli, code: str = "SUMMIT", **overrides: str | None) -> object:
    defaults = {"name": f"Venue {code}", "kind": "restaurant", "zone": "BASE-01", "seats": "40"}
    return _seed(cli, "venue-add", code, defaults, overrides)


def seed_menu(cli: Cli, code: str = "SUMMIT-DINNER", **overrides: str | None) -> object:
    defaults = {"venue": "SUMMIT", "name": f"Menu {code}", "service": "dinner"}
    return _seed(cli, "menu-add", code, defaults, overrides)


def seed_item(cli: Cli, code: str = "SOUP", **overrides: str | None) -> object:
    defaults = {
        "menu": "SUMMIT-DINNER",
        "name": f"Item {code}",
        "category": "starter",
        "price_cents": "1200",
    }
    return _seed(cli, "item-add", code, defaults, overrides)


def seed_dining_base(cli: Cli) -> None:
    """Zone, member, Summit House open with four dinner items."""
    seed_zone(cli, "BASE-01", kind="building")
    seed_member(cli)
    seed_venue(cli, name="Summit House")
    seed_menu(cli, name="Summit Dinner")
    seed_item(cli, name="Tomato Soup", allergens="dairy", dietary="vegetarian", prep_minutes="10")
    seed_item(
        cli,
        "STEAK",
        name="Ribeye Steak",
        category="main",
        price_cents="4200",
        allergens="dairy",
        prep_minutes="25",
    )
    seed_item(
        cli,
        "SALAD",
        name="Summit Salad",
        price_cents="1500",
        allergens="sesame",
        dietary="vegan,gluten_free",
        prep_minutes="8",
    )
    seed_item(
        cli,
        "CAKE",
        name="Chocolate Cake",
        category="dessert",
        price_cents="900",
        allergens="gluten,dairy,egg",
        dietary="vegetarian",
        prep_minutes="5",
    )
    cli.ok("dining", "venue-update", "SUMMIT", "--status", "open")


def seed_reservation(cli: Cli, code: str = "RES-01", **overrides: str | None) -> object:
    defaults = {
        "venue": "SUMMIT",
        "guest": "Ana Rey",
        "party_size": "4",
        "starts_at": f"{DAY}T19:00",
    }
    return _seed(cli, "reservation-add", code, defaults, overrides)


def seed_tab(cli: Cli, code: str = "TAB-01", **overrides: str | None) -> object:
    defaults = {
        "venue": "SUMMIT",
        "guest": "Ana Rey",
        "covers": "4",
        "table": "T-7",
        "opened_at": f"{DAY}T19:05",
    }
    return _seed(cli, "tab-open", code, defaults, overrides)


def seed_ingredient(cli: Cli, code: str = "FLOUR", **overrides: str | None) -> object:
    defaults = {
        "venue": "SUMMIT",
        "name": f"Ingredient {code}",
        "unit": "gram",
        "stock_units": "5000",
        "par_units": "2000",
        "cost_cents_per_unit": "2",
    }
    return _seed(cli, "ingredient-add", code, defaults, overrides)


def dining_error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
    """One dining command must fail with exactly this stable code."""
    assert cli.error("dining", *args, exit_code=exit_code) == expected


def dining_ok(cli: Cli, leaf: str, *args: str) -> object:
    return cli.ok("dining", leaf, *args)


def dining_answer(cli: Cli, expected: int, leaf: str, *args: str) -> object:
    return answer(cli, expected, "dining", leaf, *args)


def seed_roster_shift(cli: Cli, **overrides: str | None) -> object:
    """M-01 serving the Summit dinner shift, 17:00-22:30."""
    defaults = {
        "venue": "SUMMIT",
        "member": "M-01",
        "role": "server",
        "starts_at": f"{DAY}T17:00",
        "ends_at": f"{DAY}T22:30",
    }
    return cli.ok("dining", "roster-add", *flags(**{**defaults, **overrides}))
