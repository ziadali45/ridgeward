"""K9 veterinary care, injury blocking, readiness, and summary."""

from __future__ import annotations

from conftest import Cli, answer, flags
from k9_support import (
    add_dog,
    k9_error,
    open_incident,
    seed_k9_people,
    seed_operational_dog,
)


def _vet(cli: Cli, dog: str, on_date: str, kind: str, **extra: str) -> object:
    values: dict[str, str | bool | None] = {
        "dog": dog,
        "on_date": on_date,
        "kind": kind,
        "vet_name": "Dr. Alpine",
        **extra,
    }
    return cli.ok("k9", "vet-add", *flags(**values))


def _ready_dog(cli: Cli) -> None:
    """K9-01 operational, vet-current, trained, and once deployed."""
    seed_operational_dog(cli)
    _vet(cli, "K9-01", "2026-01-05", "checkup", next_due_on="2027-01-05")
    for on_date, minutes in (("2026-01-12", "60"), ("2026-01-14", "90"), ("2026-01-16", "30")):
        cli.ok(
            "k9",
            "training-add",
            *flags(
                dog="K9-01",
                handler="M-HAN",
                on_date=on_date,
                kind="search",
                duration_minutes=minutes,
                result="pass",
            ),
        )
    open_incident(cli)
    cli.ok(
        "k9",
        "deploy-add",
        "DEP-01",
        *flags(
            dog="K9-01",
            incident="INC-01",
            deployed_at="2026-01-12T09:00",
            returned_at="2026-01-12T11:00",
            outcome="find",
            area_searched_m2="9000",
        ),
    )


def test_vet_visit_record_and_due_dates(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    visit = _vet(cli, "K9-01", "2026-01-05", "checkup", next_due_on="2027-01-05")
    assert visit == {
        "id": 1,
        "dog_code": "K9-01",
        "dog_status": "training",
        "on_date": "2026-01-05",
        "kind": "checkup",
        "vet_name": "Dr. Alpine",
        "next_due_on": "2027-01-05",
        "cleared": False,
        "notes": "",
        "effective_due_on": "2027-01-05",
    }
    vaccination = _vet(cli, "K9-01", "2026-01-06", "vaccination")
    # No explicit due date: a year after the visit.
    assert vaccination["effective_due_on"] == "2027-01-06"
    k9_error(
        cli,
        "vet_due_window_invalid",
        "vet-add",
        *flags(
            dog="K9-01",
            on_date="2026-01-07",
            kind="checkup",
            vet_name="Dr. Alpine",
            next_due_on="2026-01-07",
        ),
        exit_code=2,
    )
    k9_error(
        cli,
        "clearance_on_injury",
        "vet-add",
        *flags(
            dog="K9-01", on_date="2026-01-07", kind="injury", vet_name="Dr. Alpine", cleared=True
        ),
        exit_code=2,
    )
    listed = cli.ok("k9", "vet-list", "--dog", "K9-01", "--kind", "vaccination")
    assert [row["id"] for row in listed] == [2]


def test_injury_blocks_deployment_until_cleared(cli: Cli) -> None:
    seed_k9_people(cli)
    seed_operational_dog(cli)
    open_incident(cli)
    _vet(cli, "K9-01", "2026-01-13", "injury", notes="Cut pad")
    shown = cli.ok("k9", "dog-show", "K9-01", "--as-of", "2026-01-14")
    assert shown["injury_blocked"] is True
    k9_error(
        cli,
        "dog_injury_blocked",
        "deploy-add",
        "DEP-01",
        *flags(dog="K9-01", incident="INC-01", deployed_at="2026-01-14T09:00"),
    )
    # A plain checkup without clearance does not unblock the dog.
    _vet(cli, "K9-01", "2026-01-14", "checkup")
    k9_error(
        cli,
        "dog_injury_blocked",
        "deploy-add",
        "DEP-01",
        *flags(dog="K9-01", incident="INC-01", deployed_at="2026-01-15T09:00"),
    )
    _vet(cli, "K9-01", "2026-01-15", "checkup", cleared=True, notes="Pad healed")
    deployed = cli.ok(
        "k9",
        "deploy-add",
        "DEP-01",
        *flags(dog="K9-01", incident="INC-01", deployed_at="2026-01-15T10:00"),
    )
    assert deployed["open"] is True
    shown = cli.ok("k9", "dog-show", "K9-01", "--as-of", "2026-01-15")
    assert shown["injury_blocked"] is False
    assert [row["kind"] for row in shown["vet_visits"]] == ["injury", "checkup", "checkup"]


def test_vet_overdue_report(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    add_dog(cli, "K9-02", name="Rex", breed="Labrador", sex="male", handler="M-ALT")
    add_dog(cli, "K9-03", name="Old", breed="Labrador", sex="male", handler="M-ALT")
    cli.ok("k9", "dog-status", "K9-03", "retired", "--on-date", "2026-01-05")
    _vet(cli, "K9-01", "2025-01-10", "checkup")  # due 2026-01-10 by default interval
    report = answer(cli, 1, "k9", "vet-overdue", "--as-of", "2026-01-15")
    assert report == [
        {
            "dog_code": "K9-02",
            "dog_status": "training",
            "handler_code": "M-ALT",
            "last_visit_on": None,
            "last_visit_kind": None,
            "due_on": None,
            "days_overdue": None,
            "reason": "never_seen",
        },
        {
            "dog_code": "K9-01",
            "dog_status": "training",
            "handler_code": "M-HAN",
            "last_visit_on": "2025-01-10",
            "last_visit_kind": "checkup",
            "due_on": "2026-01-10",
            "days_overdue": 5,
            "reason": "overdue",
        },
    ]
    _vet(cli, "K9-01", "2026-01-15", "checkup", next_due_on="2027-01-15")
    _vet(cli, "K9-02", "2026-01-15", "vaccination", next_due_on="2027-01-15")
    assert answer(cli, 0, "k9", "vet-overdue", "--as-of", "2026-01-15") == []


def test_weight_logs_exact_tenths(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    first = cli.ok("k9", "weight-add", *flags(dog="K9-01", on_date="2026-01-05", kg_x10="245"))
    assert first == {
        "id": 1,
        "dog_code": "K9-01",
        "on_date": "2026-01-05",
        "kg_x10": 245,
        "notes": "",
        "change_kg_x10": None,
    }
    second = cli.ok("k9", "weight-add", *flags(dog="K9-01", on_date="2026-02-05", kg_x10="238"))
    assert second["change_kg_x10"] == -7
    k9_error(
        cli,
        "out_of_range",
        "weight-add",
        *flags(dog="K9-01", on_date="2026-02-06", kg_x10="2450"),
        exit_code=2,
    )
    shown = cli.ok("k9", "dog-show", "K9-01", "--as-of", "2026-02-06")
    assert shown["latest_weight_kg_x10"] == 238
    assert [row["change_kg_x10"] for row in shown["weights"]] == [None, -7]


def test_readiness_blockers_and_rest(cli: Cli) -> None:
    seed_k9_people(cli)
    _ready_dog(cli)
    add_dog(cli, "K9-02", name="Pup", breed="Labrador", sex="male", handler="M-ALT")
    # Twelve hours after the 11:00 return the dog is still resting.
    resting = answer(cli, 1, "k9", "readiness", "--at", "2026-01-12T18:00")
    by_code = {row["dog_code"]: row for row in resting}
    assert by_code["K9-01"] == {
        "dog_code": "K9-01",
        "dog_status": "operational",
        "handler_code": "M-HAN",
        "ready": False,
        "blockers": ["rest_insufficient"],
        "cert_valid": True,
        "vet_due_on": "2027-01-05",
        "training_minutes": 180,
        "target_minutes": 180,
        "last_returned_at": "2026-01-12T11:00:00",
        "rest_until": "2026-01-12T23:00:00",
    }
    assert by_code["K9-02"]["blockers"] == [
        "not_operational",
        "certification_invalid",
        "vet_never_seen",
        "training_below_target",
    ]
    # Later, the operational dog is ready; the pup does not fail the report.
    later = answer(cli, 0, "k9", "readiness", "--at", "2026-01-15T12:00")
    assert {row["dog_code"]: row["ready"] for row in later} == {"K9-01": True, "K9-02": False}
    # A stricter rest rule makes the same moment unready again.
    strict = answer(cli, 1, "k9", "readiness", "--at", "2026-01-15T12:00", "--rest-hours", "96")
    assert {row["dog_code"]: row["blockers"] for row in strict}["K9-01"] == ["rest_insufficient"]


def test_readiness_currently_deployed_and_injury(cli: Cli) -> None:
    seed_k9_people(cli)
    seed_operational_dog(cli)
    _vet(cli, "K9-01", "2026-01-05", "checkup", next_due_on="2027-01-05")
    open_incident(cli)
    cli.ok(
        "k9",
        "deploy-add",
        "DEP-01",
        *flags(dog="K9-01", incident="INC-01", deployed_at="2026-01-12T09:00"),
    )
    report = answer(cli, 1, "k9", "readiness", "--at", "2026-01-12T12:00", "--target-minutes", "1")
    assert report[0]["blockers"] == ["training_below_target", "currently_deployed"]
    _vet(cli, "K9-01", "2026-01-13", "injury")
    hurt = answer(cli, 1, "k9", "readiness", "--at", "2026-01-13T12:00", "--target-minutes", "1")
    assert "injury_blocked" in hurt[0]["blockers"]


def test_summary_and_handler_workload_exact(cli: Cli) -> None:
    seed_k9_people(cli)
    _ready_dog(cli)
    add_dog(cli, "K9-02", name="Pup", breed="Labrador", sex="male", handler="M-ALT")
    summary = answer(cli, 1, "k9", "summary", "--as-of", "2026-01-15")
    assert summary == {
        "as_of": "2026-01-15",
        "dogs": 2,
        "by_status": {"training": 1, "operational": 1, "rest": 0, "retired": 0},
        "ready": 1,
        "ready_dogs": ["K9-01"],
        "unready_operational": [],
        "certifications_expiring": 0,
        "vet_overdue": 1,
        "deployments": 1,
        "deployments_open": 0,
        "finds": 1,
        "training_minutes_week": 150,
        "training_sessions_week": 2,
        "problems": 1,
    }
    workload = cli.ok("k9", "handler-workload", "--as-of", "2026-01-15", "--days", "90")
    assert workload == [
        {
            "handler_code": "M-HAN",
            "handler_name": "Member M-HAN",
            "dogs": 1,
            "operational_dogs": 1,
            "deployments": 1,
            "deployment_minutes": 120,
            "training_sessions": 2,
            "training_minutes": 150,
            "window_days": 90,
            "from_on": "2025-10-18",
            "to_on": "2026-01-15",
        },
        {
            "handler_code": "M-ALT",
            "handler_name": "Member M-ALT",
            "dogs": 1,
            "operational_dogs": 0,
            "deployments": 0,
            "deployment_minutes": 0,
            "training_sessions": 0,
            "training_minutes": 0,
            "window_days": 90,
            "from_on": "2025-10-18",
            "to_on": "2026-01-15",
        },
    ]
