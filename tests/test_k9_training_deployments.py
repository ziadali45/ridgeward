"""K9 training targets and incident deployments."""

from __future__ import annotations

from conftest import Cli, answer, flags
from k9_support import (
    add_dog,
    deploy_dog,
    deploy_error,
    k9_error,
    open_incident,
    seed_deployable,
    seed_dog,
    seed_operational_dog,
    training_error,
    training_session,
)


def test_training_session_record_and_refusals(cli: Cli) -> None:
    seed_dog(cli)
    session = training_session(cli, "K9-01", "2026-01-12", "60", notes="Buried subjects x2")
    assert session == {
        "id": 1,
        "dog_code": "K9-01",
        "handler_code": "M-HAN",
        "on_date": "2026-01-12",
        "kind": "search",
        "duration_minutes": 60,
        "result": "pass",
        "notes": "Buried subjects x2",
    }
    training_error(cli, "out_of_range", exit_code=2, duration_minutes="0")
    training_error(cli, "date_in_future", exit_code=2, on_date="2999-01-13")
    listed = cli.ok("k9", "training-list", "--dog", "K9-01", "--kind", "search")
    assert [row["id"] for row in listed] == [1]
    assert cli.ok("k9", "training-list", "--kind", "agility") == []
    cli.ok("k9", "dog-status", "K9-01", "retired", "--on-date", "2026-01-20")
    training_error(cli, "dog_retired", on_date="2026-01-21")


def test_weekly_training_target_report(cli: Cli) -> None:
    seed_dog(cli)
    add_dog(cli, "K9-02", name="Rex", breed="Labrador", sex="male", handler="M-ALT")
    add_dog(cli, "K9-03", name="Old", breed="Labrador", sex="male", handler="M-ALT")
    cli.ok("k9", "dog-status", "K9-03", "retired", "--on-date", "2026-01-05")
    training_session(cli, "K9-01", "2026-01-12", "60")
    training_session(cli, "K9-01", "2026-01-14", "90", kind="scent", result="partial")
    training_session(cli, "K9-01", "2026-01-18", "30", kind="obedience")
    training_session(cli, "K9-01", "2026-01-19", "120")  # next week, excluded
    training_session(cli, "K9-02", "2026-01-13", "45", handler="M-ALT", result="fail")
    report = answer(cli, 1, "k9", "training-weekly", "--as-of", "2026-01-15")
    assert report == [
        {
            "dog_code": "K9-02",
            "dog_status": "training",
            "handler_code": "M-ALT",
            "week_start": "2026-01-12",
            "week_end": "2026-01-18",
            "sessions": 1,
            "passes": 0,
            "minutes": 45,
            "target_minutes": 180,
            "deficit_minutes": 135,
            "met": False,
        },
        {
            "dog_code": "K9-01",
            "dog_status": "training",
            "handler_code": "M-HAN",
            "week_start": "2026-01-12",
            "week_end": "2026-01-18",
            "sessions": 3,
            "passes": 2,
            "minutes": 180,
            "target_minutes": 180,
            "deficit_minutes": 0,
            "met": True,
        },
    ]
    lowered = answer(
        cli, 0, "k9", "training-weekly", "--week-start", "2026-01-12", "--target-minutes", "45"
    )
    assert [row["met"] for row in lowered] == [True, True]
    k9_error(
        cli,
        "week_start_not_monday",
        "training-weekly",
        "--week-start",
        "2026-01-13",
        exit_code=2,
    )


def test_deployment_lifecycle_exact(cli: Cli) -> None:
    seed_deployable(cli)
    assert deploy_dog(cli) == {
        "id": 1,
        "code": "DEP-01",
        "dog_code": "K9-01",
        "incident_code": "INC-01",
        "incident_status": "reported",
        "handler_code": "M-HAN",
        "substitute_reason": "",
        "deployed_at": "2026-01-12T09:00:00",
        "returned_at": None,
        "outcome": None,
        "area_searched_m2": 0,
        "notes": "",
        "substitute": False,
        "duration_minutes": None,
        "open": True,
    }
    assert [r["code"] for r in cli.ok("k9", "deploy-list", "--open-only")] == ["DEP-01"]
    k9_error(
        cli,
        "area_searched_required",
        "deploy-close",
        "DEP-01",
        *flags(returned_at="2026-01-12T11:30", outcome="find"),
        exit_code=2,
    )
    closed = cli.ok(
        "k9",
        "deploy-close",
        "DEP-01",
        *flags(returned_at="2026-01-12T11:30", outcome="find", area_searched_m2="12000"),
    )
    assert (closed["duration_minutes"], closed["open"], closed["outcome"]) == (150, False, "find")
    k9_error(
        cli,
        "deployment_already_closed",
        "deploy-close",
        "DEP-01",
        *flags(returned_at="2026-01-12T12:00", outcome="no_find", area_searched_m2="10"),
    )
    assert cli.ok("k9", "deploy-list", "--open-only") == []
    assert [r["code"] for r in cli.ok("k9", "deploy-list", "--outcome", "find")] == ["DEP-01"]


def test_deployment_gates(cli: Cli) -> None:
    seed_dog(cli)  # still in training
    open_incident(cli)
    deploy_error(cli, "dog_not_operational")
    seed_operational_dog(cli, "K9-02", name="Rex", breed="Labrador", sex="male")
    deploy_error(  # certificate lapsed by the deployment date
        cli, "k9_certification_required", dog="K9-02", deployed_at="2026-06-02T09:00"
    )
    deploy_error(cli, "incident_not_found", dog="K9-02", incident="INC-99")
    cli.ok("incident", "advance", "INC-01", "dispatched", "--at", "2026-01-10T09:00")
    cli.ok("incident", "advance", "INC-01", "on_scene", "--at", "2026-01-10T10:00")
    cli.ok("incident", "advance", "INC-01", "resolved", "--at", "2026-01-10T12:00")
    deploy_error(cli, "incident_not_open", dog="K9-02")
    assert cli.ok("k9", "deploy-list") == []


def test_substitute_handler_and_overlap(cli: Cli) -> None:
    seed_deployable(cli)
    deploy_error(cli, "substitute_reason_required", exit_code=2, handler="M-ALT")
    deploy_error(cli, "substitute_reason_unexpected", exit_code=2, substitute_reason="Handler ill")
    subbed = deploy_dog(cli, handler="M-ALT", substitute_reason="Handler ill")
    assert (subbed["substitute"], subbed["handler_code"]) == (True, "M-ALT")
    deploy_error(cli, "deployment_overlap", code="DEP-02", deployed_at="2026-01-13T09:00")
    cli.ok(
        "k9",
        "deploy-close",
        "DEP-01",
        *flags(returned_at="2026-01-12T10:00", outcome="stood_down"),
    )
    deploy_error(  # backdated into the closed window still overlaps
        cli,
        "deployment_overlap",
        code="DEP-02",
        deployed_at="2026-01-12T09:30",
        returned_at="2026-01-12T10:30",
        outcome="no_find",
        area_searched_m2="500",
    )
    nxt = deploy_dog(  # starting at the return time is a fresh deployment
        cli,
        "DEP-02",
        deployed_at="2026-01-12T10:00",
        returned_at="2026-01-12T11:00",
        outcome="no_find",
        area_searched_m2="8000",
    )
    assert nxt["duration_minutes"] == 60


def test_deployment_stats_exact(cli: Cli) -> None:
    seed_deployable(cli)
    deploy_dog(cli, returned_at="2026-01-12T11:30", outcome="find", area_searched_m2="12000")
    deploy_dog(
        cli,
        "DEP-02",
        deployed_at="2026-01-13T09:00",
        returned_at="2026-01-13T10:00",
        outcome="stood_down",
    )
    deploy_dog(cli, "DEP-03", deployed_at="2026-01-14T09:00")
    assert cli.ok("k9", "deploy-stats") == {
        "deployments": 3,
        "open": 1,
        "closed": 2,
        "by_outcome": {"find": 1, "no_find": 0, "stood_down": 1},
        "deployment_minutes": 210,
        "deployment_hours_x100": 350,
        "area_searched_m2": 12000,
        "from_on": None,
        "to_on": None,
    }
    windowed = cli.ok("k9", "deploy-stats", "--from-on", "2026-01-13", "--to-on", "2026-01-13")
    assert (windowed["deployments"], windowed["deployment_minutes"]) == (1, 60)
    deploy_error(
        cli,
        "deployment_return_incomplete",
        code="DEP-04",
        exit_code=2,
        deployed_at="2026-01-15T09:00",
        outcome="find",
        area_searched_m2="10",
    )


def test_training_window_and_deployment_filters(cli: Cli) -> None:
    seed_deployable(cli)
    training_session(cli, "K9-01", "2026-01-12", "60")
    training_session(cli, "K9-01", "2026-01-20", "45", kind="agility", result="partial")
    windowed = cli.ok("k9", "training-list", "--from-on", "2026-01-13", "--to-on", "2026-01-31")
    assert [(row["on_date"], row["kind"]) for row in windowed] == [("2026-01-20", "agility")]
    k9_error(
        cli,
        "date_window_invalid",
        "training-list",
        "--from-on",
        "2026-03-01",
        "--to-on",
        "2026-02-01",
        exit_code=2,
    )
    deploy_dog(
        cli,
        handler="M-ALT",
        substitute_reason="Handler on leave",
        returned_at="2026-01-12T10:30",
        outcome="no_find",
        area_searched_m2="4000",
    )
    by_handler = cli.ok("k9", "deploy-list", "--handler", "M-ALT")
    assert [(row["code"], row["substitute"]) for row in by_handler] == [("DEP-01", True)]
    by_incident = cli.ok("k9", "deploy-list", "--incident", "INC-01")
    assert [row["duration_minutes"] for row in by_incident] == [90]
    assert cli.ok("k9", "deploy-list", "--dog", "K9-01", "--outcome", "find") == []


def test_deployment_show_by_code(cli: Cli) -> None:
    seed_deployable(cli)
    deploy_dog(
        cli,
        returned_at="2026-01-12T12:00",
        outcome="find",
        area_searched_m2="15000",
        notes="Subject located under debris",
    )
    shown = cli.ok("k9", "deploy-show", "DEP-01")
    assert shown["duration_minutes"] == 180
    assert shown["area_searched_m2"] == 15000
    assert shown["notes"] == "Subject located under debris"
    assert shown["incident_status"] == "reported"
    k9_error(cli, "deployment_not_found", "deploy-show", "DEP-99")
