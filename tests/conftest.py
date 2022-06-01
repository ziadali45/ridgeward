"""Shared fixtures and seed helpers: a fresh database and a CLI runner."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from ridgeward.cli import main

ACTOR = "dispatch"


class Cli:
    """Run the real entry point and capture exit code plus parsed JSON."""

    def __init__(self, db_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.db_path = db_path
        self._capsys = capsys

    @property
    def capsys(self) -> pytest.CaptureFixture[str]:
        """The capture fixture, for building a second runner on one test."""
        return self._capsys

    def run(self, *args: str, actor: str | None = ACTOR) -> tuple[int, str, str]:
        argv = ["--db", str(self.db_path)]
        if actor is not None:
            argv += ["--actor", actor]
        argv += list(args)
        code = main(argv)
        captured = self._capsys.readouterr()
        return code, captured.out, captured.err

    def json(self, *args: str, actor: str | None = ACTOR) -> tuple[int, object, str]:
        code, out, err = self.run("--json", *args, actor=actor)
        payload = json.loads(out) if out.strip() else None
        return code, payload, err

    def ok(self, *args: str, actor: str | None = ACTOR) -> object:
        code, payload, err = self.json(*args, actor=actor)
        assert code == 0, f"expected success, got {code}: {err}"
        return payload

    def error(self, *args: str, exit_code: int = 1, actor: str | None = ACTOR) -> str:
        """Run a command that must fail; return its stable error code."""
        code, _, err = self.json(*args, actor=actor)
        assert code == exit_code, f"expected exit {exit_code}, got {code}: {err}"
        return str(json.loads(err)["error"])


@pytest.fixture()
def cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Cli:
    runner = Cli(tmp_path / "ridgeward.db", capsys)
    code, _, err = runner.run("init")
    assert code == 0, err
    return runner


def seed_member(
    cli: Cli,
    code: str = "M-01",
    *,
    role: str = "lead",
    certs: tuple[str, ...] = ("patrol", "first_aid"),
    expires_on: str = "2027-06-01",
) -> None:
    cli.ok(
        "member",
        "add",
        code,
        "--name",
        f"Member {code}",
        "--role",
        role,
        "--joined-on",
        "2024-11-01",
    )
    for kind in certs:
        cli.ok(
            "cert",
            "add",
            "--member",
            code,
            "--kind",
            kind,
            "--issued-on",
            "2025-01-01",
            "--expires-on",
            expires_on,
        )


def seed_zone(cli: Cli, code: str = "T-01", *, kind: str = "trail") -> None:
    cli.ok("zone", "add", code, "--name", f"Zone {code}", "--kind", kind)


def seed_zone_and_member(cli: Cli) -> None:
    """The common starting pair: one trail zone and one lead member."""
    seed_zone(cli)
    seed_member(cli)


def seed_open_incident(cli: Cli, code: str = "INC-01") -> object:
    """Report a minor incident in zone T-01 and return its record."""
    return cli.ok(
        "incident",
        "report",
        code,
        *flags(title="Skier down", severity="minor", zone="T-01"),
    )


def answer(cli: Cli, expected: int, *args: str) -> object:
    """Run a command whose exit code is part of the answer."""
    code, payload, err = cli.json(*args)
    assert code == expected, f"expected exit {expected}, got {code}: {err}"
    return payload


def flags(**values: str | bool | None) -> tuple[str, ...]:
    """Build CLI flag arguments from keyword values.

    ``flags(member="M-01", low_only=True)`` becomes
    ``("--member", "M-01", "--low-only")``; None values are omitted so
    optional flags stay absent instead of passing an empty string.
    """
    built: list[str] = []
    for name, value in values.items():
        if value is None or value is False:
            continue
        built.append("--" + name.replace("_", "-"))
        if value is not True:
            built.append(value)
    return tuple(built)


SeedMember = Callable[..., None]


@pytest.fixture()
def people(cli: Cli) -> Cli:
    """Debrief cast and zone, with no incident yet (debrief_support)."""
    from debrief_support import seed_people

    seed_people(cli)
    return cli


@pytest.fixture()
def resolved(people: Cli) -> Cli:
    """The cast plus INC-01 resolved, ready to schedule a debrief."""
    from debrief_support import seed_resolved_incident

    seed_resolved_incident(people)
    return people


@pytest.fixture()
def held(resolved: Cli) -> Cli:
    """DB-01 held with quorum present and a summary recorded."""
    from debrief_support import seed_held_debrief

    seed_held_debrief(resolved)
    return resolved
