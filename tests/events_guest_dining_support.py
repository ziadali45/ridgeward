"""Shared operational hill for events/guest/dining dashboard and briefing suites."""

import pytest

from conftest import Cli, day_offset, flags, seed_member, seed_zone, seeded_cli
from dining_support import seed_item, seed_menu, seed_reservation, seed_tab, seed_venue
from event_support import add_event, assign_required, enter, open_event, start_event
from guest_support import seed_access, seed_feedback, seed_lost


def _seed_operational(cli: Cli) -> None:
    """A working hill with exactly one problem of each new kind.

    RACE-01 is open today, RACE-02 is running today with one checked
    in; Summit House is open with one tab standing, while the North
    venue closed with tomorrow's reservation still live against it.
    One glove sits seventy days past retention, one critical
    complaint is past both SLA deadlines (a low praise report is
    not), and tomorrow's adaptive lesson has no guide yet.
    """
    seed_zone(cli)
    seed_member(cli, certs=())
    seed_member(cli, "M-02", role="patroller", certs=())
    today = day_offset(0)
    open_event(cli, starts_at=f"{today}T09:00", ends_at=f"{today}T12:00")
    add_event(cli, "RACE-02", starts_at=f"{today}T10:00", ends_at=f"{today}T13:00")
    assign_required(cli, "RACE-02")
    cli.ok("event", "status", "RACE-02", "open")
    enter(cli, "ENT-01", "Ana Senior", "1990-05-01", "female", event="RACE-02")
    cli.ok("event", "check-in", "ENT-01", *flags(bib="11", at=f"{today}T08:15"))
    start_event(cli, "RACE-02")
    seed_venue(cli, zone="T-01", name="Summit House")
    seed_menu(cli)
    seed_item(cli)
    cli.ok("dining", "venue-update", "SUMMIT", "--status", "open")
    seed_tab(cli, opened_at=f"{today}T12:05")
    seed_venue(cli, "NORTH", zone="T-01", name="North Lodge", status="seasonal")
    seed_reservation(cli, venue="NORTH", starts_at=f"{day_offset(1)}T19:00")
    cli.ok("dining", "venue-update", "NORTH", "--status", "closed")
    seed_lost(
        cli,
        kind="glove",
        description="Single red glove",
        detail="Torn thumb seam",
        zone="T-01",
        storage="Lost property bin 3",
        found_at=f"{day_offset(-100)}T10:00",
    )
    seed_feedback(cli, received_at=f"{day_offset(-2)}T09:00")
    seed_feedback(
        cli,
        "FB-02",
        kind="praise",
        severity="low",
        summary="Patrol helped our daughter",
        received_at=f"{day_offset(-2)}T09:00",
    )
    seed_access(cli, starts_at=f"{day_offset(1)}T09:00", ends_at=f"{day_offset(1)}T11:00")


@pytest.fixture()
def hill(cli: Cli) -> Cli:
    """The round-09 operational hill every count/briefing test starts from."""
    return seeded_cli(cli, _seed_operational)
