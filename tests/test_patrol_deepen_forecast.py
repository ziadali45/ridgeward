"""Patrol-core deepening: forecast problem and danger trends."""

from conftest import Cli
from test_forecast_bulletins import (
    add_evidence,
    add_problem,
    draft,
    publish,
    published_bulletin,
    rate,
)


def _second_bulletin(cli: Cli) -> None:
    draft(cli, "B-02", valid_from="2027-01-11T06:00:00", valid_until="2027-01-12T06:00:00")
    rate(cli, "B-02", level=2)
    add_problem(cli, "B-02", type="storm_slab", likelihood="possible", size="3")
    add_problem(
        cli,
        "B-02",
        type="wind_slab",
        aspects="NE",
        likelihood="likely",
        size="2",
        advice="Avoid lee slopes.",
    )
    add_evidence(cli, "B-02", observed="2027-01-10T10:00:00")
    publish(cli, "B-02")


def test_problem_trends_half_on_half(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli, "B-01")
    _second_bulletin(forecast_cli)
    payload = forecast_cli.ok(
        "forecast", "problem-trends", "--at", "2027-01-12T00:00:00", "--days", "2"
    )
    assert payload["from_at"] == "2027-01-10T00:00:00"
    assert payload["midpoint_at"] == "2027-01-11T00:00:00"
    assert payload["bulletins"] == 2
    assert payload["problems"] == 3
    rows = {row["problem_type"]: row for row in payload["by_type"]}
    assert rows["wind_slab"] == {
        "problem_type": "wind_slab",
        "count": 2,
        "first_half": 1,
        "second_half": 1,
        "max_destructive_size": 2,
        "regions": 1,
        "delta": 0,
    }
    assert rows["storm_slab"]["delta"] == 1
    assert rows["storm_slab"]["max_destructive_size"] == 3
    assert payload["rising_types"] == ["storm_slab"]
    assert payload["falling_types"] == []
    assert payload["by_likelihood"]["likely"] == 2
    assert payload["by_likelihood"]["possible"] == 1
    assert payload["by_likelihood"]["unlikely"] == 0
    scoped = forecast_cli.ok(
        "forecast",
        "problem-trends",
        "--at",
        "2027-01-12T00:00:00",
        "--days",
        "2",
        "--region",
        "FR-01",
    )
    assert scoped["problems"] == 3
    assert (
        forecast_cli.error("forecast", "problem-trends", "--region", "FR-99") == "region_not_found"
    )


def test_danger_trends_per_band(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli, "B-01")  # alpine 3, rising
    _second_bulletin(forecast_cli)  # alpine 2, rising
    payload = forecast_cli.ok(
        "forecast", "danger-trends", "--at", "2027-01-12T00:00:00", "--days", "2"
    )
    assert payload["bulletins"] == 2
    alpine = payload["bands"]["alpine"]
    assert alpine == {
        "ratings": 2,
        "avg_level_x100": 250,
        "max_level": 3,
        "considerable_or_worse": 1,
        "rising": 2,
        "falling": 0,
        "first_half_avg_x100": 300,
        "second_half_avg_x100": 200,
    }
    assert payload["bands"]["treeline"]["ratings"] == 0
    assert payload["bands"]["treeline"]["avg_level_x100"] is None
    assert payload["earliest_overall_danger"] == 3
    assert payload["latest_overall_danger"] == 2
    assert payload["overall_delta"] == -1
    assert payload["peak_overall_danger"] == 3


def test_forecast_trends_empty_window(forecast_cli: Cli) -> None:
    problems = forecast_cli.ok(
        "forecast", "problem-trends", "--at", "2027-01-12T00:00:00", "--days", "2"
    )
    assert problems["bulletins"] == 0
    assert problems["problems"] == 0
    assert problems["by_type"] == []
    assert problems["rising_types"] == []
    danger = forecast_cli.ok(
        "forecast", "danger-trends", "--at", "2027-01-12T00:00:00", "--days", "2"
    )
    assert danger["bulletins"] == 0
    assert danger["earliest_overall_danger"] is None
    assert danger["latest_overall_danger"] is None
    assert danger["overall_delta"] is None
    assert danger["peak_overall_danger"] is None
    assert danger["bands"]["alpine"]["ratings"] == 0
    assert problems["midpoint_at"] == "2027-01-11T00:00:00"
    assert problems["falling_types"] == []
    assert danger["bands"]["below_treeline"]["max_level"] is None
    assert danger["bands"]["treeline"]["considerable_or_worse"] == 0
    assert problems["by_likelihood"]["almost_certain"] == 0
