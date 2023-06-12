"""Patrol-core deepening: avalanche path history."""

from conftest import Cli, flags, seed_member, seed_zone


def _mission(cli: Cli, code: str, path: str, planned: str) -> None:
    cli.ok(
        "avalanche",
        "mission-add",
        code,
        *flags(path=path, lead="M-01", method="remote_system", planned_at=planned),
    )


def test_path_history_release_rate_and_staleness(cli: Cli) -> None:
    seed_zone(cli, "B-01", kind="bowl")
    seed_member(cli, "M-01", certs=("patrol", "first_aid", "avalanche_level_2"))
    cli.ok("avalanche", "path-add", "PATH-01", *flags(zone="B-01", name="North", aspect="NE"))
    cli.ok("avalanche", "path-add", "PATH-02", *flags(zone="B-01", name="South", aspect="S"))
    _mission(cli, "MIS-01", "PATH-01", "2026-01-01T05:30:00")
    cli.ok("avalanche", "mission-advance", "MIS-01", "in_progress", "--at", "2026-01-01T05:35:00")
    cli.ok(
        "avalanche",
        "mission-advance",
        "MIS-01",
        "completed",
        *flags(
            at="2026-01-01T06:00:00",
            result="small_release",
            crown_depth_cm="35",
            release_width_m="40",
        ),
    )
    _mission(cli, "MIS-02", "PATH-01", "2026-01-08T05:30:00")
    cli.ok("avalanche", "mission-advance", "MIS-02", "in_progress", "--at", "2026-01-08T05:35:00")
    cli.ok(
        "avalanche",
        "mission-advance",
        "MIS-02",
        "completed",
        *flags(at="2026-01-08T06:00:00", result="no_release"),
    )
    code, payload, _ = cli.json("avalanche", "path-history", "--as-of", "2026-01-20")
    assert code == 1  # PATH-02 never completed; PATH-01 is 12 days out
    rows = {row["path_code"]: row for row in payload["paths"]}
    assert rows["PATH-01"]["missions"] == 2
    assert rows["PATH-01"]["completed"] == 2
    assert rows["PATH-01"]["releases"] == 1
    assert rows["PATH-01"]["release_rate_pct_x100"] == 5000
    assert rows["PATH-01"]["max_crown_depth_cm"] == 35
    assert rows["PATH-01"]["max_release_width_m"] == 40
    assert rows["PATH-01"]["days_since_last_completed"] == 12
    assert rows["PATH-01"]["stale"] is False
    assert rows["PATH-01"]["last_result"] == "no_release"
    assert rows["PATH-02"]["days_since_last_completed"] is None
    assert rows["PATH-02"]["stale"] is True
    assert payload["stale_count"] == 1
    only = cli.ok("avalanche", "path-history", "--path", "PATH-01", "--as-of", "2026-01-20")
    assert [row["path_code"] for row in only["paths"]] == ["PATH-01"]
    assert cli.error("avalanche", "path-history", "--path", "PATH-99") == "control_path_not_found"


def test_path_history_no_paths(cli: Cli) -> None:
    payload = cli.ok("avalanche", "path-history", "--as-of", "2026-01-20")
    assert payload["paths"] == []
    assert payload["stale_count"] == 0
    assert payload["stale_after_days"] == 14
    assert payload["as_of"] == "2026-01-20"
