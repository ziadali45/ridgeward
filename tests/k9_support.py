"""Seed and command helpers for the K9 programme tests.

The cast is a handler, an independent assessor, and a second handler
for reassignment and substitute deployments. Dogs are born
2022-01-15 and certified for avalanche search across the first half
of 2026 unless a test says otherwise, so ages, validity windows,
and weekly targets are exact. Error helpers carry the default flag
sets so each test states only what makes its case different.
"""

from __future__ import annotations

from conftest import Cli, flags, seed_member, seed_zone


def seed_k9_people(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-HAN", role="patroller", certs=())
    seed_member(cli, "M-ASS", role="lead", certs=())
    seed_member(cli, "M-ALT", role="patroller", certs=())


def add_dog(cli: Cli, code: str = "K9-01", **overrides: str | None) -> object:
    values: dict[str, str | bool | None] = {
        "name": "Bora",
        "breed": "Border Collie",
        "born_on": "2022-01-15",
        "sex": "female",
        "handler": "M-HAN",
        **overrides,
    }
    return cli.ok("k9", "dog-add", code, *flags(**values))


def seed_dog(cli: Cli, code: str = "K9-01", **overrides: str | None) -> object:
    """The cast plus one training dog."""
    seed_k9_people(cli)
    return add_dog(cli, code, **overrides)


def add_cert(cli: Cli, dog: str = "K9-01", **overrides: str | None) -> object:
    values: dict[str, str | bool | None] = {
        "dog": dog,
        "kind": "avalanche_search",
        "issued_on": "2025-06-01",
        "expires_on": "2026-06-01",
        "assessor": "M-ASS",
        **overrides,
    }
    return cli.ok("k9", "cert-add", *flags(**values))


def make_operational(cli: Cli, code: str = "K9-01", on_date: str = "2026-01-10") -> object:
    add_cert(cli, code)
    return cli.ok("k9", "dog-status", code, "operational", "--on-date", on_date)


def seed_operational_dog(cli: Cli, code: str = "K9-01", **overrides: str | None) -> object:
    add_dog(cli, code, **overrides)
    return make_operational(cli, code)


def open_incident(cli: Cli, code: str = "INC-01") -> object:
    return cli.ok(
        "incident",
        "report",
        code,
        *flags(
            title="Buried skier",
            severity="serious",
            zone="T-01",
            lead="M-ASS",
            reported_at="2026-01-10T08:00",
        ),
    )


def seed_deployable(cli: Cli) -> None:
    """Cast, operational K9-01, and open incident INC-01."""
    seed_k9_people(cli)
    seed_operational_dog(cli)
    open_incident(cli)


def k9_error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
    """One K9 command must fail with exactly this stable code."""
    assert cli.error("k9", *args, exit_code=exit_code) == expected


def dog_add_error(
    cli: Cli, expected: str, code: str = "K9-02", exit_code: int = 1, **overrides: str | None
) -> None:
    values: dict[str, str | bool | None] = {
        "name": "Rex",
        "breed": "Labrador",
        "born_on": "2021-05-01",
        "sex": "male",
        "handler": "M-ALT",
        **overrides,
    }
    k9_error(cli, expected, "dog-add", code, *flags(**values), exit_code=exit_code)


def cert_error(cli: Cli, expected: str, exit_code: int = 1, **overrides: str | bool | None) -> None:
    values: dict[str, str | bool | None] = {
        "dog": "K9-01",
        "kind": "obedience",
        "issued_on": "2026-01-01",
        "expires_on": "2027-01-01",
        "assessor": "M-ASS",
        **overrides,
    }
    k9_error(cli, expected, "cert-add", *flags(**values), exit_code=exit_code)


def operational_error(cli: Cli, on_date: str) -> None:
    """Moving K9-01 to operational on that day lacks a valid cert."""
    k9_error(
        cli,
        "k9_certification_required",
        "dog-status",
        "K9-01",
        "operational",
        "--on-date",
        on_date,
    )


def training_session(cli: Cli, dog: str, on_date: str, minutes: str, **extra: str) -> object:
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


def training_error(cli: Cli, expected: str, exit_code: int = 1, **overrides: str | None) -> None:
    values: dict[str, str | bool | None] = {
        "dog": "K9-01",
        "handler": "M-HAN",
        "on_date": "2026-01-13",
        "kind": "scent",
        "duration_minutes": "30",
        "result": "pass",
        **overrides,
    }
    k9_error(cli, expected, "training-add", *flags(**values), exit_code=exit_code)


def _deploy_values(overrides: dict[str, str | None]) -> dict[str, str | bool | None]:
    return {
        "dog": "K9-01",
        "incident": "INC-01",
        "deployed_at": "2026-01-12T09:00",
        **overrides,
    }


def deploy_dog(cli: Cli, code: str = "DEP-01", **overrides: str | None) -> object:
    return cli.ok("k9", "deploy-add", code, *flags(**_deploy_values(overrides)))


def deploy_error(
    cli: Cli, expected: str, code: str = "DEP-01", exit_code: int = 1, **overrides: str | None
) -> None:
    k9_error(
        cli,
        expected,
        "deploy-add",
        code,
        *flags(**_deploy_values(overrides)),
        exit_code=exit_code,
    )


def vet_visit(cli: Cli, dog: str, on_date: str, kind: str, **extra: str | bool) -> object:
    values: dict[str, str | bool | None] = {
        "dog": dog,
        "on_date": on_date,
        "kind": kind,
        "vet_name": "Dr. Alpine",
        **extra,
    }
    return cli.ok("k9", "vet-add", *flags(**values))


def vet_error(cli: Cli, expected: str, exit_code: int = 1, **overrides: str | bool) -> None:
    values: dict[str, str | bool | None] = {
        "dog": "K9-01",
        "on_date": "2026-01-07",
        "kind": "checkup",
        "vet_name": "Dr. Alpine",
        **overrides,
    }
    k9_error(cli, expected, "vet-add", *flags(**values), exit_code=exit_code)


def add_weight(cli: Cli, on_date: str, kg_x10: str, dog: str = "K9-01") -> object:
    return cli.ok("k9", "weight-add", *flags(dog=dog, on_date=on_date, kg_x10=kg_x10))
