"""Shared seed builders for the ticketing test suites.

Every scenario starts from the same resort: lift zone LIFT-01 and
bowl zone BOWL-01, six products (adult/youth/bowl day passes, a
five-day pass, a season pass with a 1 February refund cutoff, and a
twenty-point pass), and two gates charging two and three points.
Sales default to 5 January 2026 for a 35-year-old holder, valid
from 10 January, so every derived date is exact.
"""

from __future__ import annotations

from conftest import Cli, answer, flag_values, flags, seed_zone

ADULT_BIRTH = "1990-06-15"
YOUTH_BIRTH = "2012-01-01"
CHILD_BIRTH = "2020-03-01"
SENIOR_BIRTH = "1950-01-01"
SOLD_ON = "2026-01-05"
VALID_FROM = "2026-01-10"


def _seed(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    return cli.ok("ticket", leaf, code, *flags(**{**defaults, **overrides}))


def seed_product(cli: Cli, code: str = "DAY-ADULT", **overrides: str | None) -> object:
    defaults = {"name": f"Product {code}", "kind": "day", "price_cents": "8000"}
    return _seed(cli, "product-add", code, defaults, overrides)


def seed_gate(cli: Cli, code: str = "GATE-01", **overrides: str | None) -> object:
    defaults = {"zone": "LIFT-01", "name": f"Gate {code}", "points_cost": "2"}
    return _seed(cli, "gate-add", code, defaults, overrides)


def seed_ticket_base(cli: Cli) -> None:
    """Zones, the six catalogue products, and both entry gates."""
    seed_zone(cli, "LIFT-01", kind="lift")
    seed_zone(cli, "BOWL-01", kind="bowl")
    seed_product(cli)
    seed_product(cli, "DAY-YOUTH", age_band="youth", price_cents="5000")
    seed_product(cli, "BOWL-DAY", price_cents="6000", zone="BOWL-01")
    seed_product(cli, "MULTI5", kind="multi_day", validity_days="5", price_cents="30000")
    seed_product(
        cli,
        "SEASON",
        kind="season",
        validity_days="120",
        price_cents="90000",
        refund_cutoff_on="2026-02-01",
    )
    seed_product(
        cli, "POINTS20", kind="points", validity_days="90", points="20", price_cents="20000"
    )
    seed_gate(cli)
    seed_gate(cli, "GATE-02", zone="BOWL-01", points_cost="3")


def sell_pass(cli: Cli, code: str = "PASS-01", **overrides: str | None) -> object:
    defaults = flag_values(
        product="DAY-ADULT",
        holder="Ana Rey",
        birth_date=ADULT_BIRTH,
        sold_on=SOLD_ON,
        valid_from=VALID_FROM,
    )
    return _seed(cli, "sell", code, defaults, overrides)


def scan_pass(
    cli: Cli,
    expected: int = 0,
    *,
    pass_code: str = "PASS-01",
    gate: str = "GATE-01",
    at: str = "2026-01-10T09:00",
) -> object:
    return answer(cli, expected, "ticket", "scan", "--pass", pass_code, "--gate", gate, "--at", at)


def ticket_error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
    """One ticket command must fail with exactly this stable code."""
    assert cli.error("ticket", *args, exit_code=exit_code) == expected


def ticket_ok(cli: Cli, leaf: str, *args: str) -> object:
    return cli.ok("ticket", leaf, *args)


def ticket_answer(cli: Cli, expected: int, leaf: str, *args: str) -> object:
    return answer(cli, expected, "ticket", leaf, *args)
