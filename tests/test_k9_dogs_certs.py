"""K9 dog register, status gates, and certifications."""

from __future__ import annotations

from conftest import Cli, answer, flags
from k9_support import (
    add_cert,
    add_dog,
    cert_error,
    dog_add_error,
    k9_error,
    k9_validation_error,
    make_operational,
    operational_error,
    seed_k9_people,
)


def test_dog_record_exact_with_derived_age(dog_cli: Cli) -> None:
    assert dog_cli.ok("k9", "dog-list", "--as-of", "2026-01-15") == [
        {
            "id": 1,
            "code": "K9-01",
            "name": "Bora",
            "breed": "Border Collie",
            "born_on": "2022-01-15",
            "sex": "female",
            "status": "training",
            "handler_code": "M-HAN",
            "handler_name": "Member M-HAN",
            "notes": "",
            "certification_count": 0,
            "deployment_count": 0,
            "training_count": 0,
            "latest_weight_kg_x10": None,
            "age_days": 1461,
            "age_years": 4,
        }
    ]


def test_dog_registration_refusals(dog_cli: Cli) -> None:
    dog_add_error(dog_cli, "duplicate_dog_code", code="K9-01")
    dog_add_error(dog_cli, "member_not_found", handler="M-NOPE")
    dog_cli.ok("member", "add", "M-OLD", *flags(name="Gone", role="patroller", status="inactive"))
    dog_add_error(dog_cli, "member_not_active", handler="M-OLD")
    dog_add_error(dog_cli, "k9_certification_required", status="operational")
    dog_add_error(dog_cli, "date_in_future", exit_code=2, born_on="2999-05-01")
    assert [dog["code"] for dog in dog_cli.ok("k9", "dog-list")] == ["K9-01"]


def test_operational_status_requires_valid_avalanche_cert(dog_cli: Cli) -> None:
    operational_error(dog_cli, "2026-01-10")
    add_cert(dog_cli, kind="tracking")  # tracking does not substitute
    operational_error(dog_cli, "2026-01-10")
    assert make_operational(dog_cli)["status"] == "operational"
    dog_cli.ok("k9", "dog-status", "K9-01", "rest", "--on-date", "2026-02-01")
    operational_error(dog_cli, "2026-06-02")  # certificate lapsed the day before
    back = dog_cli.ok("k9", "dog-status", "K9-01", "operational", "--on-date", "2026-06-01")
    assert back["status"] == "operational"


def test_retirement_is_terminal(dog_cli: Cli) -> None:
    retired = dog_cli.ok("k9", "dog-status", "K9-01", "retired", "--on-date", "2026-01-10")
    assert retired["status"] == "retired"
    for target in ("training", "operational", "rest", "retired"):
        k9_error(dog_cli, "invalid_state_transition", "dog-status", "K9-01", target)
    k9_error(dog_cli, "dog_retired", "dog-update", "K9-01", "--name", "Old Bora")
    cert_error(dog_cli, "dog_retired")


def test_handler_change_is_audited(dog_cli: Cli) -> None:
    k9_error(dog_cli, "handler_unchanged", "dog-update", "K9-01", "--handler", "M-HAN")
    k9_validation_error(dog_cli, "no_changes", "dog-update", "K9-01")
    updated = dog_cli.ok("k9", "dog-update", "K9-01", "--handler", "M-ALT", "--name", "Bora II")
    assert (updated["handler_code"], updated["name"]) == ("M-ALT", "Bora II")
    entries = dog_cli.ok("audit", "list", "--entity", "k9_dog")
    assert entries[0]["action"] == "update"
    assert entries[0]["detail"] == {
        "code": "K9-01",
        "fields": ["handler", "name"],
        "handler_from": "M-HAN",
        "handler_to": "M-ALT",
    }
    cert_error(dog_cli, "assessor_is_handler", assessor="M-ALT")


def test_certification_rules_and_states(dog_cli: Cli) -> None:
    cert = add_cert(dog_cli)
    assert {k: v for k, v in cert.items() if k not in ("state", "days_to_expiry")} == {
        "id": 1,
        "dog_code": "K9-01",
        "dog_status": "training",
        "kind": "avalanche_search",
        "issued_on": "2025-06-01",
        "expires_on": "2026-06-01",
        "assessor_code": "M-ASS",
        "notes": "",
    }
    cert_error(
        dog_cli, "duplicate_k9_certification", kind="avalanche_search", expires_on="2027-01-01"
    )
    cert_error(
        dog_cli,
        "certification_window_invalid",
        exit_code=2,
        kind="tracking",
        expires_on="2026-01-01",
    )
    cert_error(
        dog_cli,
        "date_before_birth",
        exit_code=2,
        kind="tracking",
        issued_on="2021-01-01",
        expires_on="2022-01-01",
    )
    listed = dog_cli.ok("k9", "cert-list", "--dog", "K9-01", "--as-of", "2026-05-02")
    assert [(row["state"], row["days_to_expiry"]) for row in listed] == [("valid", 30)]
    lapsed = dog_cli.ok("k9", "cert-list", "--as-of", "2026-06-02")
    assert [(row["state"], row["days_to_expiry"]) for row in lapsed] == [("expired", -1)]
    early = dog_cli.ok("k9", "cert-list", "--as-of", "2025-05-01")
    assert [row["state"] for row in early] == ["upcoming"]


def test_cert_expiring_report_exit_codes_and_renewal(dog_cli: Cli) -> None:
    add_cert(dog_cli)
    assert answer(dog_cli, 0, "k9", "cert-expiring", "--as-of", "2026-04-01") == []
    soon = answer(dog_cli, 1, "k9", "cert-expiring", "--as-of", "2026-05-02")
    assert [(r["dog_code"], r["state"], r["days_to_expiry"]) for r in soon] == [
        ("K9-01", "valid", 30)
    ]
    expired = answer(dog_cli, 1, "k9", "cert-expiring", "--as-of", "2026-07-01")
    assert [(r["state"], r["days_to_expiry"]) for r in expired] == [("expired", -30)]
    add_cert(dog_cli, issued_on="2026-06-02", expires_on="2027-06-02")  # renewal supersedes
    assert answer(dog_cli, 0, "k9", "cert-expiring", "--as-of", "2026-07-01") == []
    dog_cli.ok("k9", "dog-status", "K9-01", "retired", "--on-date", "2026-07-02")
    assert answer(dog_cli, 0, "k9", "cert-expiring", "--as-of", "2027-07-01") == []


def test_dog_show_composes_certifications(dog_cli: Cli) -> None:
    add_cert(dog_cli)
    add_cert(dog_cli, kind="obedience", issued_on="2025-07-01", expires_on="2026-07-01")
    shown = dog_cli.ok("k9", "dog-show", "K9-01", "--as-of", "2026-01-15")
    assert shown["avalanche_cert_valid"] is True
    assert shown["injury_blocked"] is False
    assert shown["vet_due_on"] is None
    assert shown["certification_count"] == 2
    assert [row["kind"] for row in shown["certifications"]] == ["avalanche_search", "obedience"]
    k9_error(dog_cli, "dog_not_found", "dog-show", "K9-99")


def test_dog_list_filters(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    add_dog(cli, "K9-02", name="Rex", breed="Labrador", sex="male", handler="M-ALT")
    cli.ok("k9", "dog-status", "K9-02", "rest", "--on-date", "2026-01-10")
    assert [d["code"] for d in cli.ok("k9", "dog-list", "--status", "rest")] == ["K9-02"]
    assert [d["code"] for d in cli.ok("k9", "dog-list", "--handler", "M-HAN")] == ["K9-01"]
    assert [d["code"] for d in cli.ok("k9", "dog-list", "--search", "labra")] == ["K9-02"]
    assert cli.ok("k9", "dog-list", "--search", "husky") == []


def test_dog_update_fields_and_cert_expiring_window(dog_cli: Cli) -> None:
    updated = dog_cli.ok(
        "k9",
        "dog-update",
        "K9-01",
        "--breed",
        "Border Collie (working)",
        "--notes",
        "Strong indication on buried scent",
    )
    assert updated["breed"] == "Border Collie (working)"
    assert updated["notes"] == "Strong indication on buried scent"
    assert updated["handler_code"] == "M-HAN"
    add_cert(dog_cli)
    # Sixty-one days out: quiet at the default window, flagged at 61.
    assert answer(dog_cli, 0, "k9", "cert-expiring", "--as-of", "2026-04-01") == []
    flagged = answer(
        dog_cli, 1, "k9", "cert-expiring", "--as-of", "2026-04-01", "--within-days", "61"
    )
    assert [(row["kind"], row["days_to_expiry"]) for row in flagged] == [("avalanche_search", 61)]
    k9_validation_error(dog_cli, "out_of_range", "cert-expiring", "--within-days", "-1")
    by_kind = dog_cli.ok("k9", "cert-list", "--kind", "tracking", "--as-of", "2026-01-15")
    assert by_kind == []
