"""Shared seed builders for the tour test suites.

The base mountain has one fully certified guide (patrol, first
aid, both avalanche levels) and Powder Day: a four-hour guided ski
tour for eight guests at 25,000 cents a head, minimum age 16,
intermediate ability, departing 09:00 on 10 January 2026. Prices
and party sizes are chosen so discount and cancellation arithmetic
lands on exact, checkable cents.
"""

from __future__ import annotations

from conftest import Cli, answer, flag_values, flags, seed_member

DAY = "2026-01-10"
GUIDE_CERTS = ("patrol", "first_aid", "avalanche_level_1", "avalanche_level_2")


def seed_guide(cli: Cli, code: str = "M-01", **kwargs: object) -> None:
    certs = kwargs.pop("certs", GUIDE_CERTS)
    seed_member(cli, code, certs=certs, **kwargs)  # type: ignore[arg-type]


def seed_product(cli: Cli, code: str = "POWDER", **overrides: str | None) -> object:
    defaults = flag_values(
        name=f"Tour {code}",
        kind="guided_ski",
        duration_minutes="240",
        capacity="8",
        price_cents="25000",
        min_age="16",
        ability_level="intermediate",
    )
    return cli.ok("tour", "product-add", code, *flags(**{**defaults, **overrides}))


def seed_departure(cli: Cli, code: str = "DEP-01", **overrides: str | None) -> object:
    defaults = flag_values(product="POWDER", guide="M-01", starts_at=f"{DAY}T09:00")
    return cli.ok("tour", "departure-add", code, *flags(**{**defaults, **overrides}))


def seed_booking(cli: Cli, code: str = "BK-01", **overrides: str | bool | None) -> object:
    defaults = flag_values(
        departure="DEP-01",
        guest="Ana Rey",
        party_size="2",
        ability_level="advanced",
        youngest_age="21",
        waiver_signed=True,
    )
    return cli.ok("tour", "booking-add", code, *flags(**{**defaults, **overrides}))


def seed_tour_base(cli: Cli) -> None:
    """Certified guide, Powder Day product, and its 09:00 departure."""
    seed_guide(cli)
    seed_product(cli, name="Powder Day")
    seed_departure(cli)


def seed_snowcat(cli: Cli) -> object:
    """A snowcat vehicle, product, and 13:00 departure for twelve."""
    cli.ok("fleet", "vehicle-add", "CAT-01", "--name", "Big Cat", "--kind", "snowcat")
    seed_product(
        cli,
        "CAT-TOUR",
        name="Cat Nap",
        kind="snowcat",
        duration_minutes="120",
        capacity="12",
        price_cents="18000",
        min_age="6",
        ability_level="first_time",
    )
    return seed_departure(
        cli, "DEP-CAT", product="CAT-TOUR", starts_at=f"{DAY}T13:00", vehicle="CAT-01"
    )


def tour_error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
    """One tour command must fail with exactly this stable code."""
    assert cli.error("tour", *args, exit_code=exit_code) == expected


def tour_ok(cli: Cli, leaf: str, *args: str) -> object:
    return cli.ok("tour", leaf, *args)


def tour_answer(cli: Cli, expected: int, leaf: str, *args: str) -> object:
    return answer(cli, expected, "tour", leaf, *args)


def as_dict(payload: object) -> dict[str, object]:
    assert isinstance(payload, dict)
    return payload


def as_list(payload: object) -> list[dict[str, object]]:
    assert isinstance(payload, list)
    assert all(isinstance(row, dict) for row in payload)
    return payload
