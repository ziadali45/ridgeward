"""Forecast coverage, bulletin diffs, and detail derivations."""

from conftest import Cli, answer, flags
from test_forecast_bulletins import (
    AT,
    add_evidence,
    add_problem,
    adjacent_bulletin,
    draft,
    published_bulletin,
    rate,
)


def test_coverage_merges_adjacent_bulletins(forecast_cli: Cli) -> None:
    stale = answer(forecast_cli, 1, "forecast", "stale", "--at", AT)
    assert stale["coverage"] == [
        {
            "region": "FR-01",
            "covered_until": None,
            "uncovered_hours_next_72": 72.0,
            "next_published_from": None,
        }
    ]
    published_bulletin(forecast_cli, "B-01")
    adjacent_bulletin(forecast_cli)
    stale = forecast_cli.ok("forecast", "stale", "--at", AT)
    coverage = stale["coverage"][0]
    # Adjacent windows read as one continuous cover to Jan 12 06:00.
    assert coverage["covered_until"] == "2027-01-12T06:00:00"
    assert coverage["uncovered_hours_next_72"] == 30.0
    assert coverage["next_published_from"] == "2027-01-11T06:00:00"


def test_bulletin_diff_for_handover(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli, "B-01")
    draft(
        forecast_cli,
        "B-02",
        author="M-02",
        valid_from="2027-01-10T18:00:00",
        valid_until="2027-01-11T18:00:00",
        headline="Danger rising faster than expected",
    )
    rate(forecast_cli, "B-02", level=4)
    forecast_cli.ok(
        "forecast",
        "rating-set",
        "B-02",
        *flags(band="treeline", level="3", trend="steady"),
    )
    add_problem(forecast_cli, "B-02", type="persistent_slab", aspects="N,NE", size="3")
    add_evidence(forecast_cli, "B-02", observed="2027-01-10T16:00:00")
    diff = forecast_cli.ok("forecast", "diff", "B-01", "B-02")
    assert diff["same_region"] is True
    assert (diff["overall_from"], diff["overall_to"], diff["overall_delta"]) == (3, 4, 1)
    assert diff["band_changes"]["alpine"] == {
        "from_level": 3,
        "to_level": 4,
        "from_trend": "rising",
        "to_trend": "rising",
    }
    assert diff["band_changes"]["treeline"]["from_level"] is None
    assert diff["problems_added"] == ["persistent_slab"]
    assert diff["problems_removed"] == ["wind_slab"]
    assert diff["headline_changed"] is True
    assert diff["summary_changed"] is False
    assert diff["window_shift_hours"] == 12.0
    assert (diff["author_from"], diff["author_to"]) == ("M-01", "M-02")
    assert forecast_cli.error("forecast", "diff", "B-01", "B-99") == "bulletin_not_found"


def test_detail_derivations(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    rate(forecast_cli, band="alpine", level=3)
    forecast_cli.ok(
        "forecast",
        "rating-set",
        "B-01",
        *flags(band="treeline", level="2", trend="falling"),
    )
    add_problem(forecast_cli, size="3")
    add_problem(
        forecast_cli,
        type="wet_snow",
        aspects="S,SW",
        elevation_min_m="1500",
        elevation_max_m="2200",
        likelihood="possible",
        advice="Be off sunlit slopes by midday.",
    )
    add_evidence(forecast_cli)
    forecast_cli.ok(
        "forecast",
        "evidence-add",
        "B-01",
        *flags(
            kind="weather",
            summary="40cm new snow, moderate wind",
            observed_at="2027-01-10T05:00:00",
            source="summit station",
        ),
    )
    show = forecast_cli.ok("forecast", "show", "B-01")
    assert show["unrated_bands"] == ["below_treeline"]
    assert show["falling_bands"] == ["treeline"]
    assert show["aspects_covered"] == ["N", "NE", "E", "S", "SW"]
    assert show["max_destructive_size"] == 3
    assert show["evidence_by_kind"] == {"snowpack": 1, "weather": 1}
    assert show["newest_evidence_at"] == "2027-01-10T05:00:00"


def test_current_reports_coverage_and_next_scheduled(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli, "B-01")
    draft(forecast_cli, "B-02", valid_from="2027-01-11T06:00:00", valid_until="2027-01-12T06:00:00")
    answer = forecast_cli.ok("forecast", "current", "--region", "FR-01", "--at", AT)
    assert answer["coverage"]["covered_until"] == "2027-01-11T06:00:00"
    assert answer["next_scheduled"] == {
        "code": "B-02",
        "status": "draft",
        "valid_from": "2027-01-11T06:00:00",
    }
    matrix = forecast_cli.ok("forecast", "matrix", "--at", AT)
    assert matrix["regions"][0]["next_scheduled"]["code"] == "B-02"
    # Once the draft is withdrawn it no longer counts as scheduled cover.
    forecast_cli.ok("forecast", "advance", "B-02", "withdrawn")
    answer = forecast_cli.ok("forecast", "current", "--region", "FR-01", "--at", AT)
    assert answer["next_scheduled"] is None
