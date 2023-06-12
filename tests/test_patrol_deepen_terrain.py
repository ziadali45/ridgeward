"""Patrol-core deepening: terrain closure history."""

from conftest import Cli, add_closure


def test_terrain_closure_history_days_and_overdue(park_cli: Cli) -> None:
    add_closure(park_cli, "CLO-01", "2026-01-03", "2026-01-05")
    park_cli.ok("terrain", "closure-advance", "CLO-01", "active")
    park_cli.ok("terrain", "closure-advance", "CLO-01", "completed")
    add_closure(park_cli, "CLO-02", "2026-01-10", "2026-01-11")
    park_cli.ok("terrain", "closure-advance", "CLO-02", "active")
    add_closure(park_cli, "CLO-03", "2026-01-20", "2026-01-22")
    add_closure(park_cli, "CLO-04", "2026-01-25", "2026-01-26")
    park_cli.ok("terrain", "closure-advance", "CLO-04", "cancelled")
    code, payload, _ = park_cli.json("terrain", "closure-history", "--as-of", "2026-01-14")
    assert code == 1  # CLO-02 ended Jan 11 and is still active
    assert payload["closures"] == 4
    # 3 + 2 + 3 shut days; the cancelled closure adds none.
    assert payload["total_closure_days"] == 8
    feature = payload["features"][0]
    assert feature["feature_code"] == "FEA-01"
    assert feature["completed"] == 1
    assert feature["active"] == 1
    assert feature["scheduled"] == 1
    assert feature["cancelled"] == 1
    assert feature["longest_closure_days"] == 3
    assert feature["next_scheduled"]["closure_code"] == "CLO-03"
    assert feature["next_scheduled"]["starts_on"] == "2026-01-20"
    assert payload["overdue_count"] == 1
    assert payload["overdue"][0] == {
        "closure_code": "CLO-02",
        "feature_code": "FEA-01",
        "ends_on": "2026-01-11",
        "overdue_days": 3,
    }
    quiet = park_cli.ok("terrain", "closure-history", "--as-of", "2026-01-11")
    assert quiet["overdue_count"] == 0


def test_terrain_closure_history_empty(cli: Cli) -> None:
    payload = cli.ok("terrain", "closure-history", "--as-of", "2026-01-14")
    assert payload["closures"] == 0
    assert payload["total_closure_days"] == 0
    assert payload["features"] == []
    assert payload["overdue_count"] == 0
    assert payload["overdue"] == []
    assert payload["as_of"] == "2026-01-14"
    assert len(payload["features"]) == 0
