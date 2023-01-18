"""K9 veterinary care, injury blocking, readiness, and summary."""

from __future__ import annotations

from conftest import Cli, answer
from k9_support import (
    add_dog,
    add_weight,
    deploy_dog,
    deploy_error,
    k9_error,
    k9_validation_error,
    seed_deployable,
    training_session,
    vet_error,
    vet_visit,
)


def _ready_dog(cli: Cli) -> None:
    """Cast plus K9-01 operational, vet-current, trained, deployed."""
    seed_deployable(cli)
    vet_visit(cli, "K9-01", "2026-01-05", "checkup", next_due_on="2027-01-05")
    for on_date, minutes in (("2026-01-12", "60"), ("2026-01-14", "90"), ("2026-01-16", "30")):
        training_session(cli, "K9-01", on_date, minutes)
    deploy_dog(cli, returned_at="2026-01-12T11:00", outcome="find", area_searched_m2="9000")


def test_vet_visit_record_and_due_dates(dog_cli: Cli) -> None:
    visit = vet_visit(dog_cli, "K9-01", "2026-01-05", "checkup", next_due_on="2027-01-05")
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
    vaccination = vet_visit(dog_cli, "K9-01", "2026-01-06", "vaccination")
    assert vaccination["effective_due_on"] == "2027-01-06"  # visit + 365 days
    vet_error(dog_cli, "vet_due_window_invalid", exit_code=2, next_due_on="2026-01-07")
    vet_error(dog_cli, "clearance_on_injury", exit_code=2, kind="injury", cleared=True)
    listed = dog_cli.ok("k9", "vet-list", "--dog", "K9-01", "--kind", "vaccination")
    assert [row["id"] for row in listed] == [2]


def test_injury_blocks_deployment_until_cleared(deployable_cli: Cli) -> None:
    vet_visit(deployable_cli, "K9-01", "2026-01-13", "injury", notes="Cut pad")
    assert (
        deployable_cli.ok("k9", "dog-show", "K9-01", "--as-of", "2026-01-14")["injury_blocked"]
        is True
    )
    deploy_error(deployable_cli, "dog_injury_blocked", deployed_at="2026-01-14T09:00")
    vet_visit(deployable_cli, "K9-01", "2026-01-14", "checkup")  # no clearance, still blocked
    deploy_error(deployable_cli, "dog_injury_blocked", deployed_at="2026-01-15T09:00")
    vet_visit(deployable_cli, "K9-01", "2026-01-15", "checkup", cleared=True, notes="Pad healed")
    assert deploy_dog(deployable_cli, deployed_at="2026-01-15T10:00")["open"] is True
    shown = deployable_cli.ok("k9", "dog-show", "K9-01", "--as-of", "2026-01-15")
    assert shown["injury_blocked"] is False
    assert [row["kind"] for row in shown["vet_visits"]] == ["injury", "checkup", "checkup"]


def test_vet_overdue_report(dog_cli: Cli) -> None:
    add_dog(dog_cli, "K9-02", name="Rex", breed="Labrador", sex="male", handler="M-ALT")
    add_dog(dog_cli, "K9-03", name="Old", breed="Labrador", sex="male", handler="M-ALT")
    dog_cli.ok("k9", "dog-status", "K9-03", "retired", "--on-date", "2026-01-05")
    vet_visit(dog_cli, "K9-01", "2025-01-10", "checkup")  # due 2026-01-10 by default
    assert answer(dog_cli, 1, "k9", "vet-overdue", "--as-of", "2026-01-15") == [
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
    vet_visit(dog_cli, "K9-01", "2026-01-15", "checkup", next_due_on="2027-01-15")
    vet_visit(dog_cli, "K9-02", "2026-01-15", "vaccination", next_due_on="2027-01-15")
    assert answer(dog_cli, 0, "k9", "vet-overdue", "--as-of", "2026-01-15") == []


def test_weight_logs_exact_tenths(dog_cli: Cli) -> None:
    first = add_weight(dog_cli, "2026-01-05", "245")
    assert first == {
        "id": 1,
        "dog_code": "K9-01",
        "on_date": "2026-01-05",
        "kg_x10": 245,
        "notes": "",
        "change_kg_x10": None,
    }
    second = add_weight(dog_cli, "2026-02-05", "238")
    assert second["change_kg_x10"] == -7
    k9_validation_error(
        dog_cli,
        "out_of_range",
        "weight-add",
        "--dog",
        "K9-01",
        "--on-date",
        "2026-02-06",
        "--kg-x10",
        "2450",
    )
    shown = dog_cli.ok("k9", "dog-show", "K9-01", "--as-of", "2026-02-06")
    assert shown["latest_weight_kg_x10"] == 238
    assert [row["change_kg_x10"] for row in shown["weights"]] == [None, -7]


def test_readiness_blockers_and_rest(cli: Cli) -> None:
    _ready_dog(cli)
    add_dog(cli, "K9-02", name="Pup", breed="Labrador", sex="male", handler="M-ALT")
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
    later = answer(cli, 0, "k9", "readiness", "--at", "2026-01-15T12:00")
    assert {r["dog_code"]: r["ready"] for r in later} == {"K9-01": True, "K9-02": False}
    strict = answer(cli, 1, "k9", "readiness", "--at", "2026-01-15T12:00", "--rest-hours", "96")
    assert {r["dog_code"]: r["blockers"] for r in strict}["K9-01"] == ["rest_insufficient"]


def test_readiness_currently_deployed_and_injury(deployable_cli: Cli) -> None:
    vet_visit(deployable_cli, "K9-01", "2026-01-05", "checkup", next_due_on="2027-01-05")
    deploy_dog(deployable_cli)
    report = answer(
        deployable_cli, 1, "k9", "readiness", "--at", "2026-01-12T12:00", "--target-minutes", "1"
    )
    assert report[0]["blockers"] == ["training_below_target", "currently_deployed"]
    vet_visit(deployable_cli, "K9-01", "2026-01-13", "injury")
    hurt = answer(
        deployable_cli, 1, "k9", "readiness", "--at", "2026-01-13T12:00", "--target-minutes", "1"
    )
    assert "injury_blocked" in hurt[0]["blockers"]


def test_summary_and_handler_workload_exact(cli: Cli) -> None:
    _ready_dog(cli)
    add_dog(cli, "K9-02", name="Pup", breed="Labrador", sex="male", handler="M-ALT")
    assert answer(cli, 1, "k9", "summary", "--as-of", "2026-01-15") == {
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
    assert cli.ok("k9", "handler-workload", "--as-of", "2026-01-15", "--days", "90") == [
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


def test_weight_list_and_quiet_summary(deployable_cli: Cli) -> None:
    vet_visit(deployable_cli, "K9-01", "2026-01-05", "checkup", next_due_on="2027-01-05")
    add_weight(deployable_cli, "2026-01-05", "245")
    add_weight(deployable_cli, "2026-01-12", "250")
    history = deployable_cli.ok("k9", "weight-list", "K9-01")
    assert [(row["on_date"], row["kg_x10"], row["change_kg_x10"]) for row in history] == [
        ("2026-01-05", 245, None),
        ("2026-01-12", 250, 5),
    ]
    k9_error(deployable_cli, "dog_not_found", "weight-list", "K9-99")
    for on_date in ("2026-01-12", "2026-01-14", "2026-01-16"):
        training_session(deployable_cli, "K9-01", on_date, "60")
    summary = answer(deployable_cli, 0, "k9", "summary", "--as-of", "2026-01-15")
    assert summary["problems"] == 0
    assert summary["ready_dogs"] == ["K9-01"]
    assert summary["training_minutes_week"] == 120
    workload = deployable_cli.ok("k9", "handler-workload", "--as-of", "2026-01-15", "--days", "7")
    assert workload[0]["from_on"] == "2026-01-09"
    assert workload[0]["training_minutes"] == 120


def test_readiness_vet_overdue_blocker(deployable_cli: Cli) -> None:
    vet_visit(deployable_cli, "K9-01", "2025-01-10", "checkup")  # due 2026-01-10
    training_session(deployable_cli, "K9-01", "2026-01-12", "180")
    report = answer(deployable_cli, 1, "k9", "readiness", "--at", "2026-01-15T12:00")
    assert report[0]["blockers"] == ["vet_overdue"]
    assert report[0]["vet_due_on"] == "2026-01-10"


def test_readiness_single_dog_filter(deployable_cli: Cli) -> None:
    vet_visit(deployable_cli, "K9-01", "2026-01-05", "checkup", next_due_on="2027-01-05")
    add_dog(deployable_cli, "K9-02", name="Pup", breed="Labrador", sex="male", handler="M-ALT")
    training_session(deployable_cli, "K9-01", "2026-01-12", "180")
    single = answer(
        deployable_cli, 0, "k9", "readiness", "--at", "2026-01-15T12:00", "--dog", "K9-01"
    )
    assert [row["dog_code"] for row in single] == ["K9-01"]
    assert single[0]["ready"] is True
    assert single[0]["blockers"] == []
    assert single[0]["training_minutes"] == 180
    assert single[0]["cert_valid"] is True
    k9_error(deployable_cli, "dog_not_found", "readiness", "--dog", "K9-99")
