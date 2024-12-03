"""Dashboard and metrics counts for events, guest services, and dining."""

from conftest import Cli, day_offset, flags
from events_guest_dining_support import hill
from guest_support import seed_feedback

__all__ = ["hill"]

_NEW_COUNTS_TEXT = (
    "events_open events_running venues_open tabs_open lost_items_unclaimed "
    "complaints_open sla_overdue"
)

_NEW_COUNTS: tuple[str, ...] = tuple(_NEW_COUNTS_TEXT.split())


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
