"""Seed helpers for the K9 programme tests.

The cast is a handler, an independent assessor, and a second handler
for reassignment and substitute deployments. Dogs are born
2022-01-15 and certified for avalanche search across 2026 unless a
test says otherwise, so ages and validity windows are exact.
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


def k9_error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
    """One K9 command must fail with exactly this stable code."""
    assert cli.error("k9", *args, exit_code=exit_code) == expected
