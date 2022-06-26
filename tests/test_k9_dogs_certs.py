"""K9 dog register, status gates, and certifications."""

from __future__ import annotations

from conftest import Cli, answer, flags
from k9_support import add_cert, add_dog, k9_error, make_operational, seed_k9_people


def test_dog_record_exact_with_derived_age(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    listed = cli.ok("k9", "dog-list", "--as-of", "2026-01-15")
    assert listed == [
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


def test_dog_registration_refusals(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    k9_error(
        cli,
        "duplicate_dog_code",
        "dog-add",
        "K9-01",
        *flags(name="Rex", breed="Labrador", born_on="2021-05-01", sex="male", handler="M-ALT"),
    )
    k9_error(
        cli,
        "member_not_found",
        "dog-add",
        "K9-02",
        *flags(name="Rex", breed="Labrador", born_on="2021-05-01", sex="male", handler="M-NOPE"),
    )
    cli.ok("member", "add", "M-OLD", *flags(name="Gone", role="patroller", status="inactive"))
    k9_error(
        cli,
        "member_not_active",
        "dog-add",
        "K9-02",
        *flags(name="Rex", breed="Labrador", born_on="2021-05-01", sex="male", handler="M-OLD"),
    )
    k9_error(
        cli,
        "k9_certification_required",
        "dog-add",
        "K9-02",
        *flags(
            name="Rex",
            breed="Labrador",
            born_on="2021-05-01",
            sex="male",
            handler="M-ALT",
            status="operational",
        ),
    )
    k9_error(
        cli,
        "date_in_future",
        "dog-add",
        "K9-02",
        *flags(name="Rex", breed="Labrador", born_on="2999-05-01", sex="male", handler="M-ALT"),
        exit_code=2,
    )
    assert [dog["code"] for dog in cli.ok("k9", "dog-list")] == ["K9-01"]


def test_operational_status_requires_valid_avalanche_cert(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    k9_error(
        cli,
        "k9_certification_required",
        "dog-status",
        "K9-01",
        "operational",
        "--on-date",
        "2026-01-10",
    )
    # A tracking pass does not substitute for avalanche search.
    add_cert(cli, kind="tracking")
    k9_error(
        cli,
        "k9_certification_required",
        "dog-status",
        "K9-01",
        "operational",
        "--on-date",
        "2026-01-10",
    )
    moved = make_operational(cli)
    assert moved["status"] == "operational"
    # The same gate applies on a day the certificate has lapsed.
    cli.ok("k9", "dog-status", "K9-01", "rest", "--on-date", "2026-02-01")
    k9_error(
        cli,
        "k9_certification_required",
        "dog-status",
        "K9-01",
        "operational",
        "--on-date",
        "2026-06-02",
    )
    back = cli.ok("k9", "dog-status", "K9-01", "operational", "--on-date", "2026-06-01")
    assert back["status"] == "operational"


def test_retirement_is_terminal(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    retired = cli.ok("k9", "dog-status", "K9-01", "retired", "--on-date", "2026-01-10")
    assert retired["status"] == "retired"
    for target in ("training", "operational", "rest", "retired"):
        k9_error(cli, "invalid_state_transition", "dog-status", "K9-01", target)
    k9_error(cli, "dog_retired", "dog-update", "K9-01", "--name", "Old Bora")
    k9_error(
        cli,
        "dog_retired",
        "cert-add",
        *flags(
            dog="K9-01",
            kind="obedience",
            issued_on="2026-01-01",
            expires_on="2027-01-01",
            assessor="M-ASS",
        ),
    )


def test_handler_change_is_audited(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    k9_error(cli, "handler_unchanged", "dog-update", "K9-01", "--handler", "M-HAN")
    k9_error(cli, "no_changes", "dog-update", "K9-01", exit_code=2)
    updated = cli.ok("k9", "dog-update", "K9-01", "--handler", "M-ALT", "--name", "Bora II")
    assert updated["handler_code"] == "M-ALT"
    assert updated["name"] == "Bora II"
    entries = cli.ok("audit", "list", "--entity", "k9_dog")
    assert entries[0]["action"] == "update"
    assert entries[0]["detail"] == {
        "code": "K9-01",
        "fields": ["handler", "name"],
        "handler_from": "M-HAN",
        "handler_to": "M-ALT",
    }
    # The new handler may not assess the dog either.
    k9_error(
        cli,
        "assessor_is_handler",
        "cert-add",
        *flags(
            dog="K9-01",
            kind="obedience",
            issued_on="2026-01-01",
            expires_on="2027-01-01",
            assessor="M-ALT",
        ),
    )


def test_certification_rules_and_states(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    cert = add_cert(cli)
    assert {key: cert[key] for key in cert if key not in ("state", "days_to_expiry")} == {
        "id": 1,
        "dog_code": "K9-01",
        "dog_status": "training",
        "kind": "avalanche_search",
        "issued_on": "2025-06-01",
        "expires_on": "2026-06-01",
        "assessor_code": "M-ASS",
        "notes": "",
    }
    k9_error(
        cli,
        "duplicate_k9_certification",
        "cert-add",
        *flags(
            dog="K9-01",
            kind="avalanche_search",
            issued_on="2026-01-01",
            expires_on="2027-01-01",
            assessor="M-ASS",
        ),
    )
    k9_error(
        cli,
        "certification_window_invalid",
        "cert-add",
        *flags(
            dog="K9-01",
            kind="tracking",
            issued_on="2026-01-01",
            expires_on="2026-01-01",
            assessor="M-ASS",
        ),
        exit_code=2,
    )
    k9_error(
        cli,
        "date_before_birth",
        "cert-add",
        *flags(
            dog="K9-01",
            kind="tracking",
            issued_on="2021-01-01",
            expires_on="2022-01-01",
            assessor="M-ASS",
        ),
        exit_code=2,
    )
    listed = cli.ok("k9", "cert-list", "--dog", "K9-01", "--as-of", "2026-05-02")
    assert [(row["state"], row["days_to_expiry"]) for row in listed] == [("valid", 30)]
    lapsed = cli.ok("k9", "cert-list", "--as-of", "2026-06-02")
    assert [(row["state"], row["days_to_expiry"]) for row in lapsed] == [("expired", -1)]
    early = cli.ok("k9", "cert-list", "--as-of", "2025-05-01")
    assert [row["state"] for row in early] == ["upcoming"]


def test_cert_expiring_report_exit_codes_and_renewal(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    add_cert(cli)
    quiet = answer(cli, 0, "k9", "cert-expiring", "--as-of", "2026-04-01")
    assert quiet == []
    soon = answer(cli, 1, "k9", "cert-expiring", "--as-of", "2026-05-02")
    assert [(row["dog_code"], row["state"], row["days_to_expiry"]) for row in soon] == [
        ("K9-01", "valid", 30)
    ]
    expired = answer(cli, 1, "k9", "cert-expiring", "--as-of", "2026-07-01")
    assert [(row["state"], row["days_to_expiry"]) for row in expired] == [("expired", -30)]
    # A renewal supersedes the lapsed record in the report.
    add_cert(cli, issued_on="2026-06-02", expires_on="2027-06-02")
    renewed = answer(cli, 0, "k9", "cert-expiring", "--as-of", "2026-07-01")
    assert renewed == []
    # Retired dogs drop out of the report entirely.
    cli.ok("k9", "dog-status", "K9-01", "retired", "--on-date", "2026-07-02")
    assert answer(cli, 0, "k9", "cert-expiring", "--as-of", "2027-07-01") == []


def test_dog_show_composes_certifications(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    add_cert(cli)
    add_cert(cli, kind="obedience", issued_on="2025-07-01", expires_on="2026-07-01")
    shown = cli.ok("k9", "dog-show", "K9-01", "--as-of", "2026-01-15")
    assert shown["avalanche_cert_valid"] is True
    assert shown["injury_blocked"] is False
    assert shown["vet_due_on"] is None
    assert shown["certification_count"] == 2
    assert [row["kind"] for row in shown["certifications"]] == [
        "avalanche_search",
        "obedience",
    ]
    k9_error(cli, "dog_not_found", "dog-show", "K9-99")


def test_dog_list_filters(cli: Cli) -> None:
    seed_k9_people(cli)
    add_dog(cli)
    add_dog(cli, "K9-02", name="Rex", breed="Labrador", sex="male", handler="M-ALT")
    cli.ok("k9", "dog-status", "K9-02", "rest", "--on-date", "2026-01-10")
    assert [d["code"] for d in cli.ok("k9", "dog-list", "--status", "rest")] == ["K9-02"]
    assert [d["code"] for d in cli.ok("k9", "dog-list", "--handler", "M-HAN")] == ["K9-01"]
    assert [d["code"] for d in cli.ok("k9", "dog-list", "--search", "labra")] == ["K9-02"]
    assert cli.ok("k9", "dog-list", "--search", "husky") == []
