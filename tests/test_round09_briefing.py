"""Dashboard, metrics, and briefing surface for the round-09 areas.

Register exports and imports live in test_round09_integration; this
file pins how events, guest services, and dining appear in the
shared operational counts and the morning attention list.
"""

from __future__ import annotations

import pytest

from conftest import Cli, briefing_payload, day_offset, flags, seed_member, seed_zone, seeded_cli
from dining_support import seed_item, seed_menu, seed_reservation, seed_tab, seed_venue
from event_support import add_event, assign_required, enter, open_event, start_event
from guest_support import seed_access, seed_feedback, seed_lost

_NEW_COUNTS_TEXT = (
    "events_open events_running venues_open tabs_open lost_items_unclaimed "
    "complaints_open sla_overdue"
)
_NEW_COUNTS: tuple[str, ...] = tuple(_NEW_COUNTS_TEXT.split())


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


def test_dashboard_counts_new_areas(hill: Cli) -> None:
    board = hill.ok("dashboard")
    expected = {
        "events_open": 1,
        "events_running": 1,
        "venues_open": 1,
        "tabs_open": 1,
        "lost_items_unclaimed": 1,
        "complaints_open": 1,
        "sla_overdue": 1,
    }
    assert {key: board[key] for key in expected} == expected


def test_metrics_gauges_new_areas(hill: Cli) -> None:
    gauges = hill.ok("metrics")["gauges"]
    assert gauges["events_running"] == 1
    assert gauges["venues_open"] == 1
    assert gauges["complaints_open"] == 1
    code, out, err = hill.run("metrics", "--format", "prometheus")
    assert code == 0, err
    assert "ridgeward_events_running 1" in out
    assert "ridgeward_venues_open 1" in out
    assert "ridgeward_complaints_open 1" in out


def test_briefing_attention_exact(hill: Cli) -> None:
    payload = briefing_payload(hill, 1)
    assert payload["quiet"] is False
    assert payload["attention"] == [
        {
            "area": "events",
            "item": "RACE-02",
            "detail": "Event RACE-02 running in zone T-01 (1 confirmed, 1 checked in)",
        },
        {
            "area": "guest",
            "item": "FB-01",
            "detail": (
                f"complaint critical past its both SLA "
                f"(response due {day_offset(-2)}T11:00:00, "
                f"resolution due {day_offset(-1)}T09:00:00)"
            ),
        },
        {
            "area": "guest",
            "item": "LF-01",
            "detail": (
                f"glove in Lost property bin 3 at retention since {day_offset(-70)} (70d past)"
            ),
        },
        {
            "area": "guest",
            "item": "AC-01",
            "detail": (
                f"adaptive_lesson for Ben Osei starts {day_offset(1)}T09:00:00 "
                "with no guide assigned"
            ),
        },
        {
            "area": "dining",
            "item": "NORTH",
            "detail": "North Lodge is closed with 1 live reservations and 0 open tabs",
        },
    ]
    assert payload["attention_count"] == 5
    header = payload["header"]
    for key in _NEW_COUNTS:
        assert key in header, key
    assert header["events_running"] == 1
    assert header["venues_open"] == 1
    assert header["complaints_open"] == 1
    assert header["sla_overdue"] == 1
    board = hill.ok("dashboard")
    assert all(board[key] == value for key, value in header.items())


def test_round09_counts_start_at_zero_and_briefing_is_quiet(cli: Cli) -> None:
    board = cli.ok("dashboard")
    assert {key: board[key] for key in _NEW_COUNTS} == dict.fromkeys(_NEW_COUNTS, 0)
    gauges = cli.ok("metrics")["gauges"]
    assert gauges["events_running"] == 0
    assert gauges["venues_open"] == 0
    assert gauges["complaints_open"] == 0
    payload = briefing_payload(cli, 0)
    assert payload["quiet"] is True
    assert payload["attention"] == []
    assert payload["header"]["events_running"] == 0
    assert payload["header"]["sla_overdue"] == 0


def test_dashboard_counts_exclude_settled_work(hill: Cli) -> None:
    """Full, seasonal, claimed, and responded are not the open counts."""
    # A second complaint, answered inside its response window but
    # still unclosed past resolution: open, and still SLA-overdue.
    seed_feedback(
        hill,
        "FB-03",
        severity="high",
        summary="Gondola queue moved slowly",
        received_at=f"{day_offset(-10)}T09:00",
    )
    hill.ok(
        "guest",
        "feedback-respond",
        "FB-03",
        *flags(response="We added queue staff", at=f"{day_offset(-10)}T12:00"),
    )
    board = hill.ok("dashboard")
    assert board["complaints_open"] == 2
    assert board["sla_overdue"] == 2
    # Claiming the glove takes it out of the unclaimed count.
    hill.ok(
        "guest",
        "lost-claim",
        "LF-01",
        *flags(claimant="Ben Osei", proof="Torn thumb seam", at=f"{day_offset(-1)}T09:00"),
    )
    assert hill.ok("dashboard")["lost_items_unclaimed"] == 0
    # The seasonal-to-closed North venue never counted as open, and
    # closing Summit House drops the open-venue count to zero even
    # though its tab still stands open against it.
    hill.ok("dining", "venue-update", "SUMMIT", "--status", "closed")
    board = hill.ok("dashboard")
    assert board["venues_open"] == 0
    assert board["tabs_open"] == 1
    assert hill.ok("metrics")["gauges"]["venues_open"] == 0


def test_briefing_for_a_past_date_judges_that_day(hill: Cli) -> None:
    """Yesterday's briefing sees yesterday's running event and SLA."""
    payload = briefing_payload(hill, 1, "--on-date", day_offset(-1))
    items = [(row["area"], row["item"]) for row in payload["attention"]]
    # The race runs today, not yesterday; the complaint was already
    # past both deadlines by yesterday's end, and the glove was
    # already past retention.
    assert ("events", "RACE-02") not in items
    assert ("guest", "FB-01") in items
    assert ("guest", "LF-01") in items
    # Tomorrow's unassigned lesson is still ahead of yesterday, so
    # it stands on yesterday's list too, guide still to find.
    assert ("guest", "AC-01") in items
    assert payload["on_date"] == day_offset(-1)


def test_briefing_header_carries_round09_counts(hill: Cli) -> None:
    """The header repeats every round-09 dashboard count verbatim."""
    header = briefing_payload(hill, 1)["header"]
    assert header["events_open"] == 1
    assert header["tabs_open"] == 1
    assert header["lost_items_unclaimed"] == 1
    areas = [row["area"] for row in briefing_payload(hill, 1)["attention"]]
    assert areas == ["events", "guest", "guest", "guest", "dining"]


def test_full_event_is_not_counted_open(cli: Cli) -> None:
    """Capacity earns full, and full is not taking entries."""
    seed_zone(cli)
    seed_member(cli, certs=())
    seed_member(cli, "M-02", role="patroller", certs=())
    open_event(cli, capacity="1")
    assert cli.ok("dashboard")["events_open"] == 1
    enter(cli, "ENT-01", "Ana Senior", "1990-05-01", "female")
    board = cli.ok("dashboard")
    assert board["events_open"] == 0
    assert board["events_running"] == 0
    shown = cli.ok("event", "show", "RACE-01")
    assert shown["status"] == "full"
    assert shown["spots_remaining"] == 0


def test_plainly_closed_venue_stays_off_briefing(cli: Cli) -> None:
    """Closed with nothing promised is a normal morning state."""
    seed_zone(cli, "BASE-01", kind="building")
    seed_venue(cli, zone="BASE-01", name="Summit House")
    seed_venue(cli, "NORTH", zone="BASE-01", name="North Lodge", status="seasonal")
    payload = briefing_payload(cli, 0)
    assert payload["attention"] == []
    assert payload["header"]["venues_open"] == 0
    assert payload["header"]["tabs_open"] == 0


def test_retention_boundary_day_is_attention(cli: Cli) -> None:
    """An item reaching its retention date today is already listed."""
    seed_zone(cli, "LODGE-01", kind="building")
    seed_lost(
        cli,
        kind="glove",
        description="Single red glove",
        detail="Torn thumb seam",
        zone="LODGE-01",
        storage="Lost property bin 3",
        found_at=f"{day_offset(-30)}T10:00",
    )
    payload = briefing_payload(cli, 1)
    assert payload["attention"] == [
        {
            "area": "guest",
            "item": "LF-01",
            "detail": (
                f"glove in Lost property bin 3 at retention since {day_offset(0)} (0d past)"
            ),
        }
    ]


def test_assigned_guide_and_answered_complaint_clear_attention(cli: Cli) -> None:
    """Assigning the guide and answering in window quiet the list."""
    seed_zone(cli)
    seed_member(cli, certs=())
    seed_access(cli, starts_at=f"{day_offset(1)}T09:00", ends_at=f"{day_offset(1)}T11:00")
    seed_feedback(cli, severity="low", received_at=f"{day_offset(0)}T08:00")
    payload = briefing_payload(cli, 1)
    assert [(row["area"], row["item"]) for row in payload["attention"]] == [("guest", "AC-01")]
    cli.ok("guest", "access-assign", "AC-01", *flags(guide="M-01"))
    payload = briefing_payload(cli, 0)
    assert payload["quiet"] is True
    board = cli.ok("dashboard")
    assert board["complaints_open"] == 1
    assert board["sla_overdue"] == 0


def test_multi_day_running_event_covers_briefing_day(cli: Cli) -> None:
    """A festival running across today is named, not just starters."""
    seed_zone(cli)
    seed_member(cli, certs=())
    seed_member(cli, "M-02", role="patroller", certs=())
    add_event(
        cli,
        "FEST-01",
        kind="festival",
        starts_at=f"{day_offset(-1)}T10:00",
        ends_at=f"{day_offset(1)}T16:00",
        capacity="500",
    )
    assign_required(cli, "FEST-01")
    cli.ok("event", "status", "FEST-01", "open")
    enter(cli, "ENT-09", "Fay Festival", "1995-06-01", "female", event="FEST-01")
    start_event(cli, "FEST-01")
    payload = briefing_payload(cli, 1)
    assert payload["attention"] == [
        {
            "area": "events",
            "item": "FEST-01",
            "detail": "Event FEST-01 running in zone T-01 (1 confirmed, 0 checked in)",
        }
    ]
    assert payload["header"]["events_running"] == 1
    assert payload["header"]["events_open"] == 0


def test_metrics_table_counts_cover_round09_tables(hill: Cli) -> None:
    """Every round-09 table is counted, with the seeded row counts."""
    counts = hill.ok("metrics")["table_counts"]
    expected = {
        "events": 2,
        "event_officials": 4,
        "event_entries": 1,
        "event_results": 0,
        "event_protests": 0,
        "guest_lost_items": 1,
        "guest_feedback": 2,
        "guest_access_requests": 1,
        "guest_groups": 0,
        "dining_venues": 2,
        "dining_menus": 1,
        "dining_items": 1,
        "dining_reservations": 1,
        "dining_tabs": 1,
        "dining_tab_lines": 0,
        "dining_tab_adjustments": 0,
        "dining_tab_payments": 0,
        "dining_ingredients": 0,
        "dining_stock_movements": 0,
        "dining_roster_shifts": 0,
    }
    assert {table: counts[table] for table in expected} == expected
    code, out, err = hill.run("metrics", "--format", "prometheus")
    assert code == 0, err
    assert "# HELP ridgeward_events_running Open-work gauge: events_running." in out
    assert "# TYPE ridgeward_venues_open gauge" in out
    assert "# HELP ridgeward_complaints_open Open-work gauge: complaints_open." in out
    assert 'ridgeward_table_rows{table="events"} 2' in out
    assert 'ridgeward_table_rows{table="dining_tabs"} 1' in out
