"""Shared seed builders for the banquet test suites.

The base venue has one open ballroom (200 seated, 300
standing, 250 theatre, 160 cabaret, 250,000-cent rental), a
wedding package at 12,345 cents per head with a 50-guest
minimum, and a member-linked coordinator. The base booking is
121 guests on 12 September 2026: package money 1,493,745
cents, total 1,743,745, deposit tranches 435,936 + 871,873 +
435,936, staffing ratios 9 servers, 3 bartenders, 2 chefs.
Figures are chosen so schedule, tier, and ratio arithmetic
lands on exact, checkable values.
"""

from __future__ import annotations

from cli_support import validation_error
from conftest import Cli, area_helpers, coded_seed, flag_seed, flags, seed_member

DAY = "2026-09-12"
__all__ = ["DAY"]

seed_space = coded_seed(
    "banquet",
    "space-add",
    "HALL-01",
    name="Space {code}",
    kind="ballroom",
    seated_capacity="200",
    standing_capacity="300",
    theatre_capacity="250",
    cabaret_capacity="160",
    rental_cents="250000",
)
seed_package = coded_seed(
    "banquet",
    "package-add",
    "PKG-01",
    name="Package {code}",
    kind="wedding",
    per_head_cents="12345",
    minimum_guests="50",
    inclusions="ceremony,catering,bar,cake",
)
seed_coordinator = coded_seed(
    "banquet", "coordinator-add", "CO-01", member="M-01", specialties="weddings,vendors,timeline"
)
seed_booking = coded_seed(
    "banquet",
    "booking-add",
    "BK-01",
    space="HALL-01",
    package="PKG-01",
    client="Ana Rey",
    starts_at=f"{DAY}T16:00",
    ends_at=f"{DAY}T23:00",
    guests="121",
    coordinator="CO-01",
)
seed_deposit = flag_seed(
    "banquet", "deposit-add", booking="BK-01", amount_cents="435936", paid_on="2026-01-15"
)
seed_menu = flag_seed(
    "banquet",
    "menu-add",
    booking="BK-01",
    course="main",
    name="Lamb upgrade",
    per_head_cents="1500",
)
seed_staffing = flag_seed(
    "banquet", "staffing-set", booking="BK-01", servers="9", bartenders="3", chefs="2"
)
seed_milestone = coded_seed(
    "banquet",
    "milestone-add",
    "MS-01",
    booking="BK-01",
    kind="menu_final",
    title="Final menu",
    due_on="2026-08-29",
)

banquet_ok, banquet_error, banquet_answer, _ = area_helpers("banquet")
banquet_validation_error = validation_error(banquet_error)


def open_space(cli: Cli, code: str = "HALL-01", **overrides: str) -> object:
    seed_space(cli, code, **overrides)
    return banquet_ok(cli, "space-update", code, "--status", "open")


def seed_banquet_base(cli: Cli) -> None:
    """Coordinator, open ballroom, and the wedding package."""
    seed_member(cli, certs=())
    seed_coordinator(cli)
    open_space(cli)
    seed_package(cli)


def confirm_booking(cli: Cli, code: str = "BK-01") -> object:
    return banquet_ok(cli, "booking-status", code, "confirmed")


def ready_booking(cli: Cli, code: str = "BK-01", **overrides: str) -> object:
    """A booking with deposit paid and staffing at ratio."""
    booking = seed_booking(cli, code, **overrides)
    seed_deposit(cli, booking=code)
    seed_staffing(cli, booking=code)
    return booking


def booking_error(cli: Cli, expected: str, code: str = "BK-02", **overrides: str) -> None:
    """A refused booking-add beside the base slot, overrides winning."""
    values: dict[str, str | bool | None] = {
        "space": "HALL-01",
        "package": "PKG-01",
        "client": "Bo Lind",
        "starts_at": "2026-09-19T16:00",
        "ends_at": "2026-09-19T23:00",
        "guests": "80",
    }
    values.update(overrides)
    banquet_error(cli, expected, "booking-add", code, *flags(**values))


def cancel_booking(cli: Cli, code: str, at: str, reason: str = "plans changed") -> object:
    return banquet_ok(cli, "booking-status", code, "cancelled", "--reason", reason, "--at", at)


def flag_error(
    cli: Cli, expected: str, leaf: str, code: str | None = None, exit_code: int = 1, **kw: str
) -> None:
    """A refused banquet leaf stated as flag keywords, not raw argv."""
    args = (code,) if code else ()
    banquet_error(cli, expected, leaf, *args, *flags(**kw), exit_code=exit_code)


def deposit_refused(cli: Cli, amount_cents: str) -> None:
    """A deposit beyond the booking balance refuses, amount stated."""
    banquet_error(
        cli,
        "payment_exceeds_balance",
        "deposit-add",
        *flags(booking="BK-01", amount_cents=amount_cents),
    )


def package_validation_refused(cli: Cli, expected: str, inclusions: str) -> None:
    """An invalid package-add beside the base package, inclusions stated."""
    banquet_validation_error(
        cli,
        expected,
        "package-add",
        "PKG-02",
        *flags(
            name="Bad",
            kind="wedding",
            per_head_cents="100",
            minimum_guests="10",
            inclusions=inclusions,
        ),
    )


def seed_vendor(cli: Cli, kind: str, name: str, fee_cents: str, **extra: str) -> object:
    """A vendor on the base booking; status only when stated."""
    return banquet_ok(
        cli,
        "vendor-add",
        *flags(booking="BK-01", kind=kind, name=name, fee_cents=fee_cents, **extra),
    )
