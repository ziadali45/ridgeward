"""Shared seed builders for the ticketing test suites.

Every scenario starts from the same resort: lift zone LIFT-01 and
bowl zone BOWL-01, six products (adult/youth/bowl day passes, a
five-day pass, a season pass with a 1 February refund cutoff, and a
twenty-point pass), and two gates charging two and three points.
Sales default to 5 January 2026 for a 35-year-old holder, valid
from 10 January, so every derived date is exact.
"""

from __future__ import annotations

from cli_support import validation_error
from conftest import Cli, answer, area_helpers, coded_seed, flag_values, flags, seed_zone

ADULT_BIRTH = "1990-06-15"
YOUTH_BIRTH = "2012-01-01"
CHILD_BIRTH = "2020-03-01"
SENIOR_BIRTH = "1950-01-01"
SOLD_ON = "2026-01-05"
VALID_FROM = "2026-01-10"


seed_product = coded_seed(
    "ticket",
    "product-add",
    "DAY-ADULT",
    name="Product {code}",
    kind="day",
    price_cents="8000",
)


seed_gate = coded_seed(
    "ticket",
    "gate-add",
    "GATE-01",
    zone="LIFT-01",
    name="Gate {code}",
    points_cost="2",
)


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


sell_pass = coded_seed(
    "ticket",
    "sell",
    "PASS-01",
    product="DAY-ADULT",
    holder="Ana Rey",
    birth_date=ADULT_BIRTH,
    sold_on=SOLD_ON,
    valid_from=VALID_FROM,
)


def scan_pass(
    cli: Cli,
    expected: int = 0,
    *,
    pass_code: str = "PASS-01",
    gate: str = "GATE-01",
    at: str = "2026-01-10T09:00",
) -> object:
    return answer(cli, expected, "ticket", "scan", "--pass", pass_code, "--gate", gate, "--at", at)


ticket_ok, ticket_error, ticket_answer, _ = area_helpers("ticket")
ticket_validation_error = validation_error(ticket_error)


def sale_flags(**overrides: str | None) -> tuple[str, ...]:
    """The default adult day-pass sale flags, for refusal cases."""
    defaults = flag_values(
        product="DAY-ADULT", holder="Ana Rey", birth_date=ADULT_BIRTH, sold_on=SOLD_ON
    )
    return flags(**{**defaults, **overrides})


def sell_partner_pass(cli: Cli, code: str) -> object:
    """MULTI5 through Hotel Alpina: 30 percent off, 10 percent commission."""
    return sell_pass(
        cli,
        code,
        product="MULTI5",
        channel="partner",
        discount_pct="30",
        commission_pct="10",
        partner="Hotel Alpina",
    )
