"""Patrol-core deepening: observation trends and closure history."""

from conftest import Cli, flags, seed_zone


def _observe(cli: Cli, kind: str, at: str, **extra: str) -> None:
    cli.ok(
        "observation",
        "add",
        "--kind",
        kind,
        "--summary",
        f"{kind} note",
        "--observer",
        "M-01",
        "--observed-at",
        at,
        "--zone",
        "T-01",
        *flags(**extra),
    )


def test_observation_trends_averages_and_high_danger(zone_cli: Cli) -> None:
    _observe(
        zone_cli,
        "weather",
        "2026-01-09T08:00:00",
        temperature_c="-10",
        wind_kph="40",
        new_snow_cm="12",
    )
    _observe(
        zone_cli,
        "weather",
        "2026-01-10T08:00:00",
        temperature_c="-4",
        wind_kph="70",
        new_snow_cm="8",
    )
    _observe(zone_cli, "avalanche", "2026-01-10T09:00:00", danger_level="4")
    # Outside the 7-day window ending 2026-01-11: must not count.
    _observe(
        zone_cli,
        "weather",
        "2026-01-01T08:00:00",
        temperature_c="0",
        wind_kph="5",
        new_snow_cm="99",
    )
    code, payload, _ = zone_cli.json(
        "observation", "trends", "--as-of", "2026-01-11T00:00:00", "--days", "7"
    )
    assert code == 1
    assert payload["observations"] == 3
    weather = payload["by_kind"]["weather"]
    assert weather["avg_temperature_c_x100"] == -700
    assert weather["max_wind_kph"] == 70
    assert weather["total_new_snow_cm"] == 20
    assert weather["latest_at"] == "2026-01-10T08:00:00"
    assert payload["by_kind"]["avalanche"]["avg_danger_x100"] == 400
    assert payload["high_danger_count"] == 1
    assert payload["high_danger"][0]["danger_level"] == 4
    code, scoped, _ = zone_cli.json(
        "observation", "trends", "--as-of", "2026-01-11T00:00:00", "--zone", "T-01"
    )
    assert code == 1
    assert scoped["zone_code"] == "T-01"
    seed_zone(zone_cli, "T-02")
    empty = zone_cli.ok("observation", "trends", "--as-of", "2026-01-11T00:00:00", "--zone", "T-02")
    assert empty["observations"] == 0
    assert empty["by_kind"] == {}


def test_closure_history_minutes_and_overdue(zone_cli: Cli) -> None:
    seed_zone(zone_cli, "T-02")
    first = zone_cli.ok(
        "closure",
        "add",
        "--zone",
        "T-01",
        "--reason",
        "avalanche_risk",
        "--starts-at",
        "2026-01-10T06:00:00",
        "--ends-at",
        "2026-01-10T12:00:00",
    )
    zone_cli.ok("closure", "lift", str(first["id"]))
    zone_cli.ok(
        "closure",
        "add",
        "--zone",
        "T-02",
        "--reason",
        "weather",
        "--starts-at",
        "2026-01-10T08:00:00",
        "--ends-at",
        "2026-01-10T10:00:00",
    )
    code, payload, _ = zone_cli.json("closure", "history", "--as-of", "2026-01-10T13:00:00")
    assert code == 1  # T-02 closure is 3h past its planned end
    assert payload["closures"] == 2
    assert payload["total_closed_minutes"] == 360 + 120
    rows = {row["zone_code"]: row for row in payload["by_zone"]}
    assert rows["T-01"]["closed_minutes"] == 360
    assert rows["T-01"]["lifted"] == 1
    assert rows["T-01"]["reasons"] == {"avalanche_risk": 1}
    assert rows["T-02"]["active"] == 1
    assert rows["T-02"]["longest_closure_minutes"] == 120
    assert payload["by_reason"]["weather"] == {"closures": 1, "closed_minutes": 120}
    assert payload["overdue_count"] == 1
    assert payload["overdue"][0]["overdue_minutes"] == 180
    scoped = zone_cli.ok("closure", "history", "--as-of", "2026-01-10T13:00:00", "--zone", "T-01")
    assert scoped["total_closed_minutes"] == 360


def test_closure_history_empty(cli: Cli) -> None:
    payload = cli.ok("closure", "history", "--as-of", "2026-01-10T13:00:00")
    assert payload["closures"] == 0
    assert payload["total_closed_minutes"] == 0
    assert payload["by_zone"] == []
    assert payload["by_reason"] == {}
    assert payload["overdue"] == []
    assert payload["overdue_count"] == 0
    assert payload["zone_code"] is None
    assert payload["as_of"] == "2026-01-10T13:00:00"
