"""Shared seed builders for the dining test suites.

The base mountain has one building zone, one lead member, and the
Summit House: a 40-seat restaurant, closed until its dinner menu
carries soup, steak, salad, and cake, then opened. Prices are exact
cents chosen so tab arithmetic lands on whole figures: soup 1200,
steak 4200, salad 1500, cake 900.
"""

from area_support import validation_error
from cli_support import flags
from conftest import DAY, Cli, area_helpers, coded_seed, flag_seed, seed_member, seed_zone

seed_venue = coded_seed(
    "dining",
    "venue-add",
    "SUMMIT",
    name="Venue {code}",
    kind="restaurant",
    zone="BASE-01",
    seats="40",
)


seed_menu = coded_seed(
    "dining",
    "menu-add",
    "SUMMIT-DINNER",
    venue="SUMMIT",
    name="Menu {code}",
    service="dinner",
)


seed_item = coded_seed(
    "dining",
    "item-add",
    "SOUP",
    menu="SUMMIT-DINNER",
    name="Item {code}",
    category="starter",
    price_cents="1200",
)


def seed_dining_base(cli: Cli) -> None:
    """Zone, member, Summit House open with four dinner items."""
    seed_zone(cli, "BASE-01", kind="building")
    seed_member(cli)
    seed_summit_house(cli)


def seed_summit_house(cli: Cli) -> None:
    """Summit House open with four dinner items, zone already seeded.

    Split from the base so a suite that already seeded BASE-01 for
    another area (retail, in the payment-mix suite) can add the
    restaurant without restating the zone.
    """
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


seed_reservation = coded_seed(
    "dining",
    "reservation-add",
    "RES-01",
    venue="SUMMIT",
    guest="Ana Rey",
    party_size="4",
    starts_at=f"{DAY}T19:00",
)


seed_tab = coded_seed(
    "dining",
    "tab-open",
    "TAB-01",
    venue="SUMMIT",
    guest="Ana Rey",
    covers="4",
    table="T-7",
    opened_at=f"{DAY}T19:05",
)


seed_ingredient = coded_seed(
    "dining",
    "ingredient-add",
    "FLOUR",
    venue="SUMMIT",
    name="Ingredient {code}",
    unit="gram",
    stock_units="5000",
    par_units="2000",
    cost_cents_per_unit="2",
)


dining_ok, dining_error, dining_answer, _ = area_helpers("dining")
dining_validation_error = validation_error(dining_error)


seed_roster_shift = flag_seed(
    "dining",
    "roster-add",
    venue="SUMMIT",
    member="M-01",
    role="server",
    starts_at=f"{DAY}T17:00",
    ends_at=f"{DAY}T22:30",
)


def paid_steak_tab(cli: Cli, method: str, *, base: bool = True) -> None:
    """Summit House open, one steak tab opened and paid in full.

    The commerce suites state only the payment method; the tab,
    item, exact total with tax, and payment moment live here.
    ``base=False`` when another area base already seeded BASE-01.
    """
    if base:
        seed_dining_base(cli)
    else:
        seed_summit_house(cli)
    seed_tab(cli)
    dining_ok(cli, "tab-item-add", *flags(tab="TAB-01", item="STEAK"))
    dining_ok(
        cli,
        "tab-pay",
        "TAB-01",
        *flags(amount_cents="4568", method=method, paid_at=f"{DAY}T20:10"),
    )
