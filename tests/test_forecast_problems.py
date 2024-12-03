"""Forecast avalanche problems and evidence windows."""

from conftest import Cli, flags
from test_forecast_bulletins import add_evidence, add_problem, draft


def problem_error(cli: Cli, code: str = "B-01", exit_code: int = 2, **overrides: str) -> str:
    values = {
        "type": "storm_slab",
        "aspects": "S",
        "elevation_min_m": "2000",
        "elevation_max_m": "3000",
        "likelihood": "possible",
        "size": "1",
        "advice": "Careful.",
        **overrides,
    }
    return cli.error("forecast", "problem-add", code, *flags(**values), exit_code=exit_code)


def evidence_error(cli: Cli, observed: str, summary: str = "Field note") -> str:
    return cli.error(
        "forecast",
        "evidence-add",
        "B-01",
        *flags(kind="weather", summary=summary, observed_at=observed),
    )


def test_problem_validation_and_removal(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    added = add_problem(forecast_cli)
    problem = added["problem"]
    assert problem["aspects"] == "N,NE,E"  # canonical clockwise order
    assert problem["aspect_list"] == ["N", "NE", "E"]
    assert problem_error(forecast_cli, aspects="N,XX") == "invalid_aspects"
    assert problem_error(forecast_cli, aspects="N,N") == "duplicate_aspect"
    assert problem_error(forecast_cli, elevation_min_m="3000") == "elevation_range_invalid"
    assert problem_error(forecast_cli, size="6") == "out_of_range"
    removed = forecast_cli.ok("forecast", "problem-remove", "B-01", str(problem["id"]))
    assert removed["removed_problem_id"] == problem["id"]
    assert removed["problems"] == []
    assert (
        forecast_cli.error("forecast", "problem-remove", "B-01", str(problem["id"]))
        == "problem_not_found"
    )
    # A problem id from another bulletin is not removable through this one.
    draft(forecast_cli, "B-02")
    other = add_problem(forecast_cli, "B-02")["problem"]
    assert (
        forecast_cli.error("forecast", "problem-remove", "B-01", str(other["id"]))
        == "problem_not_found"
    )


def test_problem_cap_keeps_forecast_focused(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    kinds = ["wind_slab", "storm_slab", "wet_snow", "loose_dry", "cornice"]
    for kind in kinds:
        add_problem(forecast_cli, type=kind)
    assert len(forecast_cli.ok("forecast", "show", "B-01")["problems"]) == 5
    glide = {"type": "glide", "elevation_min_m": "1800", "likelihood": "unlikely"}
    assert problem_error(forecast_cli, exit_code=1, size="3", **glide) == "too_many_problems"


def test_evidence_window_boundaries(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    # 48 hours before valid_from is the oldest evidence that still counts.
    add_evidence(forecast_cli, observed="2027-01-08T06:00:00")
    assert (
        evidence_error(forecast_cli, "2027-01-08T05:59:59", "Old storm")
        == "evidence_outside_window"
    )
    # Observations inside the window, up to its end, are accepted.
    add_evidence(forecast_cli, observed="2027-01-11T06:00:00")
    assert (
        evidence_error(forecast_cli, "2027-01-11T06:00:01", "Too late") == "evidence_outside_window"
    )
    evidence = forecast_cli.ok("forecast", "show", "B-01")["evidence"]
    assert [entry["observed_at"] for entry in evidence] == [
        "2027-01-08T06:00:00",
        "2027-01-11T06:00:00",
    ]
