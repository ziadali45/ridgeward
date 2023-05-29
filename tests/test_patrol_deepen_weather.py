"""Patrol-core deepening: observation trends and closure history."""

from conftest import Cli, flags, seed_zone


def test_observation_trends_averages_and_high_danger(zone_cli: Cli) -> None:
    for at, temp, wind, snow in [
        ("2026-01-09T08:00:00", "-10", "40", "12"),
        ("2026-01-10T08:00:00", "-4", "70", "8"),
    ]:
        zone_cli.ok(
            "observation",
            "add",
            *flags(
                kind="weather",
                summary="Morning reading",
                observer="M-01",
                observed_at=at,
                zone="T-01",
                temperature_c=temp,
                wind_kph=wind,
                new_snow_cm=snow,
            ),
        )
    zone_cli.ok(
        "observation",
        "add",
        *flags(
            kind="avalanche",
            summary="Natural cycle on lee aspects",
            observer="M-01",
            observed_at="2026-01-10T09:00:00",
            zone="T-01",
            danger_level="4",
        ),
    )
    # Outside the 7-day window ending 2026-01-11: must not count.
    zone_cli.ok(
        "observation",
        "add",
        *flags(
            kind="weather",
            summary="Old reading",
            observer="M-01",
            observed_at="2026-01-01T08:00:00",
            zone="T-01",
            temperature_c="0",
            wind_kph="5",
            new_snow_cm="99",
        ),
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
