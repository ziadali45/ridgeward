"""Shared seed builders for the parking and shuttle test suites.

The base mountain has one building zone, one lead member, and Lot A:
10 spaces (2 EV, 1 accessible, 7 standard), 500 cents an hour past a
15-minute grace, 1000 cents per started overstay hour past an
8-hour max stay, and a 7500-cent lost-ticket fee. Figures are exact
cents chosen so exit arithmetic lands on whole values.
"""

from __future__ import annotations

from cli_support import validation_error
from conftest import Cli, area_helpers, coded_seed, flags, seed_member, seed_zone

DAY = "2026-01-10"


def _seed(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    return cli.ok("parking", leaf, code, *flags(**{**defaults, **overrides}))


seed_lot = coded_seed(
    "parking",
    "lot-add",
    "LOT-A",
    name="Lot {code}",
    zone="BASE-01",
    capacity="10",
    ev_spaces="2",
    accessible_spaces="1",
    hourly_cents="500",
    overstay_cents_per_hour="1000",
    lost_ticket_fee_cents="7500",
    grace_minutes="15",
    max_stay_minutes="480",
)


def seed_parking_base(cli: Cli) -> None:
    """Zone, member, and Lot A open with the standard rates."""
    seed_zone(cli, "BASE-01", kind="building")
    seed_member(cli)
    seed_lot(cli, name="Lot A")


seed_permit = coded_seed(
    "parking",
    "permit-add",
    "PER-01",
    kind="season",
    plate="AB123",
    holder="Ana Rey",
    valid_from="2026-01-10",
    valid_until="2026-01-19",
    price_cents="10000",
    sold_on="2026-01-01",
)


seed_entry = coded_seed(
    "parking",
    "entry-add",
    "ENT-01",
    lot="LOT-A",
    plate="XY987",
    entered_at=f"{DAY}T08:00",
)


seed_route = coded_seed(
    "parking",
    "route-add",
    "RT-01",
    name="Route {code}",
    origin="Base Lodge",
    destination="Lot A",
)


seed_stop = coded_seed(
    "parking",
    "stop-add",
    "STP-01",
    route="RT-01",
    name="Stop {code}",
    sequence="1",
)


seed_schedule = coded_seed(
    "parking",
    "schedule-add",
    "SCH-01",
    route="RT-01",
    day_kind="daily",
    first_minute="450",
    last_minute="1050",
    headway_minutes="30",
)


seed_run = coded_seed(
    "parking",
    "run-add",
    "RUN-01",
    route="RT-01",
    driver="M-01",
    vehicle_code="BUS-01",
    scheduled_start=f"{DAY}T08:00",
    scheduled_end=f"{DAY}T08:40",
    seats="40",
)


seed_incident = coded_seed(
    "parking",
    "incident-add",
    "INC-P1",
    lot="LOT-A",
    kind="abandoned",
    description="Car left overnight",
    occurred_at=f"{DAY}T07:00",
)


parking_ok, parking_error, parking_answer, _ = area_helpers("parking")
parking_validation_error = validation_error(parking_error)


# Complete a run 20 minutes late with 30 boarded, 28 alighted.
finish_run = coded_seed(
    "parking",
    "run-complete",
    "RUN-01",
    actual_start=f"{DAY}T08:20",
    actual_end=f"{DAY}T09:05",
    boarded="30",
    alighted="28",
)


# Tow an incident's vehicle at noon for 12500 cents.
tow_incident = coded_seed(
    "parking",
    "incident-resolve",
    "INC-P1",
    outcome="towed",
    resolution="Removed by tow",
    resolved_at=f"{DAY}T12:00",
    tow_company="Summit Towing",
    tow_fee_cents="12500",
)


# Refund a permit on 2026-01-15, day six of the seeded window.
refund_permit = coded_seed(
    "parking",
    "permit-refund",
    "PER-01",
    refund_on="2026-01-15",
    reason="Season cut short",
)


def seed_lot_b(cli: Cli) -> object:
    """A plain 20-space second lot with no EV or accessible bays."""
    return seed_lot(cli, "LOT-B", capacity="20", ev_spaces="0", accessible_spaces="0")


def exit_at(cli: Cli, code: str, when: str, *, lost_ticket: bool = False) -> object:
    """Scan one entry out at an exact time, optionally ticketless."""
    extra = ("--lost-ticket",) if lost_ticket else ()
    return cli.ok("parking", "entry-exit", code, "--exited-at", when, *extra)


def finish_early_run(cli: Cli, code: str = "RUN-02") -> object:
    """Complete the 09:30 run five minutes early, 12 aboard each way."""
    return finish_run(
        cli,
        code,
        actual_start=f"{DAY}T09:25",
        actual_end=f"{DAY}T10:02",
        boarded="12",
        alighted="12",
    )
