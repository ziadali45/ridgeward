"""Shared seed builders for the parking and shuttle test suites.

The base mountain has one building zone, one lead member, and Lot A:
10 spaces (2 EV, 1 accessible, 7 standard), 500 cents an hour past a
15-minute grace, 1000 cents per started overstay hour past an
8-hour max stay, and a 7500-cent lost-ticket fee. Figures are exact
cents chosen so exit arithmetic lands on whole values.
"""

from __future__ import annotations

from conftest import Cli, flag_values, flags, seed_member, seed_zone

DAY = "2026-01-10"


def _seed(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    return cli.ok("parking", leaf, code, *flags(**{**defaults, **overrides}))


def seed_lot(cli: Cli, code: str = "LOT-A", **overrides: str | None) -> object:
    defaults = flag_values(
        name=f"Lot {code}",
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
    return _seed(cli, "lot-add", code, defaults, overrides)


def seed_parking_base(cli: Cli) -> None:
    """Zone, member, and Lot A open with the standard rates."""
    seed_zone(cli, "BASE-01", kind="building")
    seed_member(cli)
    seed_lot(cli, name="Lot A")


def seed_permit(cli: Cli, code: str = "PER-01", **overrides: str | None) -> object:
    defaults = flag_values(
        kind="season",
        plate="AB123",
        holder="Ana Rey",
        valid_from="2026-01-10",
        valid_until="2026-01-19",
        price_cents="10000",
        sold_on="2026-01-01",
    )
    return _seed(cli, "permit-add", code, defaults, overrides)


def seed_entry(cli: Cli, code: str = "ENT-01", **overrides: str | None) -> object:
    defaults = flag_values(lot="LOT-A", plate="XY987", entered_at=f"{DAY}T08:00")
    return _seed(cli, "entry-add", code, defaults, overrides)


def seed_route(cli: Cli, code: str = "RT-01", **overrides: str | None) -> object:
    defaults = flag_values(name=f"Route {code}", origin="Base Lodge", destination="Lot A")
    return _seed(cli, "route-add", code, defaults, overrides)


def seed_stop(cli: Cli, code: str = "STP-01", **overrides: str | None) -> object:
    defaults = flag_values(route="RT-01", name=f"Stop {code}", sequence="1")
    return _seed(cli, "stop-add", code, defaults, overrides)


def seed_schedule(cli: Cli, code: str = "SCH-01", **overrides: str | None) -> object:
    defaults = flag_values(
        route="RT-01",
        day_kind="daily",
        first_minute="450",
        last_minute="1050",
        headway_minutes="30",
    )
    return _seed(cli, "schedule-add", code, defaults, overrides)


def seed_run(cli: Cli, code: str = "RUN-01", **overrides: str | None) -> object:
    defaults = flag_values(
        route="RT-01",
        driver="M-01",
        vehicle_code="BUS-01",
        scheduled_start=f"{DAY}T08:00",
        scheduled_end=f"{DAY}T08:40",
        seats="40",
    )
    return _seed(cli, "run-add", code, defaults, overrides)


def seed_incident(cli: Cli, code: str = "INC-P1", **overrides: str | None) -> object:
    defaults = flag_values(
        lot="LOT-A",
        kind="abandoned",
        description="Car left overnight",
        occurred_at=f"{DAY}T07:00",
    )
    return _seed(cli, "incident-add", code, defaults, overrides)


def parking_error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
    """One parking command must fail with exactly this stable code."""
    assert cli.error("parking", *args, exit_code=exit_code) == expected


def parking_ok(cli: Cli, leaf: str, *args: str) -> object:
    return cli.ok("parking", leaf, *args)


def parking_answer(cli: Cli, expected: int, leaf: str, *args: str) -> object:
    code, payload, err = cli.json("parking", leaf, *args)
    assert code == expected, f"expected exit {expected}, got {code}: {err}"
    return payload


def finish_run(cli: Cli, code: str = "RUN-01", **overrides: str | None) -> object:
    """Complete a run 20 minutes late with 30 boarded, 28 alighted."""
    defaults = flag_values(
        actual_start=f"{DAY}T08:20",
        actual_end=f"{DAY}T09:05",
        boarded="30",
        alighted="28",
    )
    return cli.ok("parking", "run-complete", code, *flags(**{**defaults, **overrides}))


def tow_incident(cli: Cli, code: str = "INC-P1", **overrides: str | None) -> object:
    """Tow an incident's vehicle at noon for 12500 cents."""
    defaults = flag_values(
        outcome="towed",
        resolution="Removed by tow",
        resolved_at=f"{DAY}T12:00",
        tow_company="Summit Towing",
        tow_fee_cents="12500",
    )
    return cli.ok("parking", "incident-resolve", code, *flags(**{**defaults, **overrides}))


def refund_permit(cli: Cli, code: str = "PER-01", **overrides: str | None) -> object:
    """Refund a permit on 2026-01-15, day six of the seeded window."""
    defaults = flag_values(refund_on="2026-01-15", reason="Season cut short")
    return cli.ok("parking", "permit-refund", code, *flags(**{**defaults, **overrides}))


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
