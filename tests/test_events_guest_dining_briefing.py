"""Morning briefing attention for events, guest services, and dining."""

from conftest import Cli, briefing_payload, day_offset, flags, seed_member, seed_zone
from dining_support import seed_venue
from event_support import add_event, assign_required, enter, open_event, start_event
from events_guest_dining_support import hill
from guest_support import seed_access, seed_feedback, seed_lost
from test_events_guest_dining_dashboard import _NEW_COUNTS

__all__ = ["hill"]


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
