"""Dashboard, metrics, and briefing over the seeded hill.

Split from ``test_terrain_debrief_wellness_integration``:
how the terrain, debrief, and wellness areas surface through
the shared operational plumbing, on the same seeded hill the
export/import suite uses.
"""

from conftest import Cli, answer
from terrain_debrief_support import morning_briefing, seed_hill


def test_dashboard_counts_new_areas(cli: Cli) -> None:
    seed_hill(cli)
    board = cli.ok("dashboard")
    assert isinstance(board, dict)
    assert board["segments_needs_repair"] == 0
    assert board["segment_checks_overdue"] == 1
    assert board["boundary_repairs_overdue"] == 0
    assert board["features_closed"] == 0
    assert board["features_maintenance"] == 0
    assert board["debriefs_overdue"] == 0
    assert board["debrief_actions_overdue"] == 1
    assert board["standdowns_active"] == 1
    assert board["wellness_flags_today"] == 1
    assert board["error_events_7d"] == 0


def test_metrics_gauges_cover_new_areas(cli: Cli) -> None:
    seed_hill(cli)
    payload = cli.ok("metrics")
    assert isinstance(payload, dict)
    gauges = payload["gauges"]
    assert isinstance(gauges, dict)
    assert gauges["segments_needs_repair"] == 0
    assert gauges["debrief_actions_open"] == 1
    assert gauges["standdowns_active"] == 1
    assert gauges["error_events_7d"] == 0
    counts = payload["table_counts"]
    assert isinstance(counts, dict)
    assert counts["boundary_segments"] == 1
    assert counts["debriefs"] == 1
    assert counts["wellness_checkins"] == 1


def test_morning_briefing_collects_attention(cli: Cli) -> None:
    seed_hill(cli)
    briefing = morning_briefing(cli)
    assert briefing["quiet"] is False
    attention = briefing["attention"]
    assert isinstance(attention, list)
    items = {(entry["area"], entry["item"]) for entry in attention}
    assert ("terrain", "SEG-01") in items
    assert ("debrief", "ACT-01") in items
    assert ("wellness", "M-02") in items
    assert ("wellness", "SD-01") in items
    assert briefing["attention_count"] == len(attention)
    header = briefing["header"]
    assert isinstance(header, dict)
    assert header["segment_checks_overdue"] == 1
    assert header["standdowns_active"] == 1
    counts = briefing["readiness_counts"]
    assert isinstance(counts, dict)
    assert counts["red"] >= 1
    assert briefing["error_events_7d"] == 0


def test_morning_briefing_quiet_on_empty_database(cli: Cli) -> None:
    briefing = answer(cli, 0, "report", "briefing")
    assert isinstance(briefing, dict)
    assert briefing["quiet"] is True
    assert briefing["attention"] == []
    assert briefing["attention_count"] == 0
