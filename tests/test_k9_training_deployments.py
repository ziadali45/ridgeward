"""K9 training targets and incident deployments."""

from __future__ import annotations

from conftest import Cli, answer, flags
from k9_support import (
    add_dog,
    k9_error,
    open_incident,
    seed_k9_people,
    seed_operational_dog,
)


def _train(cli: Cli, dog: str, on_date: str, minutes: str, **extra: str) -> object:
    values: dict[str, str | bool | None] = {
        "dog": dog,
        "handler": "M-HAN",
        "on_date": on_date,
        "kind": "search",
        "duration_minutes": minutes,
        "result": "pass",
        **extra,
    }
    return cli.ok("k9", "training-add", *flags(**values))


def test_training_session_record_and_refusals(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    session = _train(cli, "K9-01", "2026-01-12", "60", notes="Buried subjects x2")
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
    k9_error(
        cli,
        "out_of_range",
        "training-add",
        *flags(
            dog="K9-01",
            handler="M-HAN",
            on_date="2026-01-13",
            kind="scent",
            duration_minutes="0",
            result="pass",
        ),
        exit_code=2,
    )
    k9_error(
        cli,
        "date_in_future",
        "training-add",
        *flags(
            dog="K9-01",
            handler="M-HAN",
            on_date="2999-01-13",
            kind="scent",
            duration_minutes="30",
            result="pass",
        ),
        exit_code=2,
    )
    listed = cli.ok("k9", "training-list", "--dog", "K9-01", "--kind", "search")
    assert [row["id"] for row in listed] == [1]
    assert cli.ok("k9", "training-list", "--kind", "agility") == []
    cli.ok("k9", "dog-status", "K9-01", "retired", "--on-date", "2026-01-20")
    k9_error(
        cli,
        "dog_retired",
        "training-add",
        *flags(
            dog="K9-01",
            handler="M-HAN",
            on_date="2026-01-21",
            kind="scent",
            duration_minutes="30",
            result="pass",
        ),
    )


def test_weekly_training_target_report(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    add_dog(cli, "K9-02", name="Rex", breed="Labrador", sex="male", handler="M-ALT")
    add_dog(cli, "K9-03", name="Old", breed="Labrador", sex="male", handler="M-ALT")
    cli.ok("k9", "dog-status", "K9-03", "retired", "--on-date", "2026-01-05")
    _train(cli, "K9-01", "2026-01-12", "60")
    _train(cli, "K9-01", "2026-01-14", "90", kind="scent", result="partial")
    _train(cli, "K9-01", "2026-01-18", "30", kind="obedience")
    _train(cli, "K9-01", "2026-01-19", "120")  # next week, excluded
    _train(cli, "K9-02", "2026-01-13", "45", handler="M-ALT", result="fail")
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
    # A lower explicit target turns the same week green.
    lowered = answer(
        cli, 0, "k9", "training-weekly", "--week-start", "2026-01-12", "--target-minutes", "45"
    )
    assert [row["met"] for row in lowered] == [True, True]
    k9_error(
        cli, "week_start_not_monday", "training-weekly", "--week-start", "2026-01-13", exit_code=2
    )


def _deploy(cli: Cli, code: str = "DEP-01", **overrides: str | None) -> object:
    values: dict[str, str | bool | None] = {
        "dog": "K9-01",
        "incident": "INC-01",
        "deployed_at": "2026-01-12T09:00",
        **overrides,
    }
    return cli.ok("k9", "deploy-add", code, *flags(**values))


def test_deployment_lifecycle_exact(cli: Cli) -> None:
    seed_k9_people(cli)
    seed_operational_dog(cli)
    open_incident(cli)
    opened = _deploy(cli)
    assert opened == {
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
    assert [row["code"] for row in cli.ok("k9", "deploy-list", "--open-only")] == ["DEP-01"]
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
    assert closed["duration_minutes"] == 150
    assert closed["open"] is False
    assert closed["outcome"] == "find"
    k9_error(
        cli,
        "deployment_already_closed",
        "deploy-close",
        "DEP-01",
        *flags(returned_at="2026-01-12T12:00", outcome="no_find", area_searched_m2="10"),
    )
    assert cli.ok("k9", "deploy-list", "--open-only") == []
    assert [row["code"] for row in cli.ok("k9", "deploy-list", "--outcome", "find")] == ["DEP-01"]


def test_deployment_gates(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)  # still in training
    open_incident(cli)
    k9_error(
        cli,
        "dog_not_operational",
        "deploy-add",
        "DEP-01",
        *flags(dog="K9-01", incident="INC-01", deployed_at="2026-01-12T09:00"),
    )
    seed_operational_dog(cli, "K9-02", name="Rex", breed="Labrador", sex="male")
    # Certificate lapsed by the deployment date (expires 2026-06-01).
    k9_error(
        cli,
        "k9_certification_required",
        "deploy-add",
        "DEP-01",
        *flags(dog="K9-02", incident="INC-01", deployed_at="2026-06-02T09:00"),
    )
    k9_error(
        cli,
        "incident_not_found",
        "deploy-add",
        "DEP-01",
        *flags(dog="K9-02", incident="INC-99", deployed_at="2026-01-12T09:00"),
    )
    # Resolved incidents take no dogs.
    cli.ok("incident", "advance", "INC-01", "dispatched", "--at", "2026-01-10T09:00")
    cli.ok("incident", "advance", "INC-01", "on_scene", "--at", "2026-01-10T10:00")
    cli.ok("incident", "advance", "INC-01", "resolved", "--at", "2026-01-10T12:00")
    k9_error(
        cli,
        "incident_not_open",
        "deploy-add",
        "DEP-01",
        *flags(dog="K9-02", incident="INC-01", deployed_at="2026-01-12T09:00"),
    )
    assert cli.ok("k9", "deploy-list") == []


def test_substitute_handler_and_overlap(cli: Cli) -> None:
    seed_k9_people(cli)
    seed_operational_dog(cli)
    open_incident(cli)
    k9_error(
        cli,
        "substitute_reason_required",
        "deploy-add",
        "DEP-01",
        *flags(dog="K9-01", incident="INC-01", deployed_at="2026-01-12T09:00", handler="M-ALT"),
        exit_code=2,
    )
    k9_error(
        cli,
        "substitute_reason_unexpected",
        "deploy-add",
        "DEP-01",
        *flags(
            dog="K9-01",
            incident="INC-01",
            deployed_at="2026-01-12T09:00",
            substitute_reason="Handler ill",
        ),
        exit_code=2,
    )
    subbed = _deploy(cli, handler="M-ALT", substitute_reason="Handler ill")
    assert subbed["substitute"] is True
    assert subbed["handler_code"] == "M-ALT"
    # An open deployment blocks any later one for the same dog.
    k9_error(
        cli,
        "deployment_overlap",
        "deploy-add",
        "DEP-02",
        *flags(dog="K9-01", incident="INC-01", deployed_at="2026-01-13T09:00"),
    )
    cli.ok(
        "k9",
        "deploy-close",
        "DEP-01",
        *flags(returned_at="2026-01-12T10:00", outcome="stood_down"),
    )
    # Backdated into the closed window still overlaps.
    k9_error(
        cli,
        "deployment_overlap",
        "deploy-add",
        "DEP-02",
        *flags(
            dog="K9-01",
            incident="INC-01",
            deployed_at="2026-01-12T09:30",
            returned_at="2026-01-12T10:30",
            outcome="no_find",
            area_searched_m2="500",
        ),
    )
    # Starting exactly at the return time is a fresh deployment.
    nxt = _deploy(
        cli,
        "DEP-02",
        deployed_at="2026-01-12T10:00",
        returned_at="2026-01-12T11:00",
        outcome="no_find",
        area_searched_m2="8000",
    )
    assert nxt["duration_minutes"] == 60


def test_deployment_stats_exact(cli: Cli) -> None:
    seed_k9_people(cli)
    seed_operational_dog(cli)
    open_incident(cli)
    _deploy(
        cli,
        returned_at="2026-01-12T11:30",
        outcome="find",
        area_searched_m2="12000",
    )
    _deploy(
        cli,
        "DEP-02",
        deployed_at="2026-01-13T09:00",
        returned_at="2026-01-13T10:00",
        outcome="stood_down",
    )
    _deploy(cli, "DEP-03", deployed_at="2026-01-14T09:00")
    stats = cli.ok("k9", "deploy-stats")
    assert stats == {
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
    assert windowed["deployments"] == 1
    assert windowed["deployment_minutes"] == 60
    k9_error(
        cli,
        "deployment_return_incomplete",
        "deploy-add",
        "DEP-04",
        *flags(
            dog="K9-01",
            incident="INC-01",
            deployed_at="2026-01-15T09:00",
            outcome="find",
            area_searched_m2="10",
        ),
        exit_code=2,
    )
