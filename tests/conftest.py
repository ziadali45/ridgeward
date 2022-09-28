"""Shared fixtures and seed helpers: a fresh database and a CLI runner."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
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

    def init_and_bootstrap(self) -> None:
        """Init a fresh database and bootstrap the dispatch admin."""
        code, _, err = self.run("init")
        assert code == 0, err
        code, _, err = self.run("auth", "bootstrap")
        assert code == 0, err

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


# The dispatch admin every CLI test authenticates as. The secret
# travels only through the environment, exactly as in production.
TEST_SECRET = "test-dispatch-secret-0123456789"


@pytest.fixture()
def cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> Cli:
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", TEST_SECRET)
    runner = Cli(tmp_path / "ridgeward.db", capsys)
    runner.init_and_bootstrap()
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


def day_offset(offset: int) -> str:
    """An ISO date offset from today (UTC), for relative-date seeds."""
    return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()


def write_json(tmp_path: Path, name: str, payload: object) -> Path:
    """Write a JSON import payload under tmp_path and return its path."""
    target = tmp_path / name
    target.write_text(json.dumps(payload), encoding="utf-8")
    return target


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


def flag_values(
    overrides: dict[str, str | bool | None] | None = None,
    **values: str | bool | None,
) -> dict[str, str | bool | None]:
    """Seed flag defaults as a mutable dict, overrides winning.

    Support builders state their defaults once through here instead
    of repeating the annotated dict literal at every seed site; the
    override mapping travels positionally so a default and its
    override never collide as duplicate keywords.
    """
    merged = dict(values)
    merged.update(overrides or {})
    return merged


def briefing_payload(cli: Cli, expected: int, *args: str) -> dict[str, object]:
    """The morning briefing payload, asserting its quiet/not exit code."""
    code, payload, err = cli.json("report", "briefing", *args)
    assert code == expected, f"briefing exit {expected}, got {code}: {err}"
    assert isinstance(payload, dict), err
    return payload


SeedMember = Callable[..., None]


def seed_terrain_base(cli: Cli) -> None:
    """Trail zone T-01, terrain-park zone TP-01, and lead member M-01."""
    seed_zone(cli)
    seed_zone(cli, "TP-01", kind="terrain_park")
    seed_member(cli)


def _seed_terrain(
    cli: Cli, leaf: str, code: str, defaults: dict[str, str], overrides: dict[str, str | None]
) -> object:
    values: dict[str, str | bool | None] = {**defaults, **overrides}
    return cli.ok("terrain", leaf, code, *flags(**values))


def seed_segment(cli: Cli, code: str = "SEG-01", **overrides: str | None) -> object:
    return _seed_terrain(
        cli,
        "segment-add",
        code,
        {
            "zone": "T-01",
            "name": f"Segment {code}",
            "kind": "rope_line",
            "length_m": "450",
            "check_interval_days": "7",
            "installed_on": "2026-01-01",
        },
        overrides,
    )


def seed_feature(cli: Cli, code: str = "FEA-01", **overrides: str | None) -> object:
    return _seed_terrain(
        cli,
        "feature-add",
        code,
        {
            "zone": "TP-01",
            "name": f"Feature {code}",
            "kind": "jump",
            "size_m": "12",
            "built_on": "2026-01-01",
        },
        overrides,
    )


def seed_repair(cli: Cli, code: str = "REP-01", **overrides: str | None) -> object:
    return _seed_terrain(
        cli,
        "repair-add",
        code,
        {
            "segment": "SEG-01",
            "title": f"Repair {code}",
            "priority": "normal",
            "opened_on": "2026-01-06",
        },
        overrides,
    )


def seed_boundary(cli: Cli) -> None:
    """Terrain base plus segment SEG-01."""
    seed_terrain_base(cli)
    seed_segment(cli)


def seed_park(cli: Cli) -> None:
    """Terrain base plus feature FEA-01."""
    seed_terrain_base(cli)
    seed_feature(cli)


def check_segment(cli: Cli, result: str, at: str, **extra: str) -> object:
    values: dict[str, str | bool | None] = {
        "segment": "SEG-01",
        "member": "M-01",
        "result": result,
        "checked_at": at,
        **extra,
    }
    return cli.ok("terrain", "check-record", *flags(**values))


def inspect_feature(cli: Cli, result: str, at: str, **extra: str) -> object:
    values: dict[str, str | bool | None] = {
        "feature": "FEA-01",
        "member": "M-01",
        "result": result,
        "inspected_at": at,
        **extra,
    }
    return cli.ok("terrain", "inspection-record", *flags(**values))


def add_closure(cli: Cli, code: str, starts: str, ends: str) -> object:
    return cli.ok(
        "terrain",
        "closure-add",
        code,
        *flags(feature="FEA-01", starts_on=starts, ends_on=ends, reason="Reshape lip"),
    )


def terrain_error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
    """One terrain command must fail with exactly this stable code."""
    assert cli.error("terrain", *args, exit_code=exit_code) == expected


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


@pytest.fixture()
def school(cli: Cli) -> None:
    """The ski school base hill (school_support)."""
    from school_support import seed_school_base

    seed_school_base(cli)


@pytest.fixture()
def booked(cli: Cli, school: None) -> None:
    """The school base plus booking BKG-01 (4 students, GRP-01)."""
    from school_support import seed_booking

    seed_booking(cli)


@pytest.fixture()
def rented(cli: Cli, school: None) -> None:
    """The school base plus walk-in rental RNT-01 out on SKI-01."""
    from school_support import seed_rental

    seed_rental(cli)


@pytest.fixture()
def guest_cli(cli: Cli) -> Cli:
    """The guest-services resort: lodge zone, guide, sit-ski item."""
    from guest_support import seed_guest_base

    seed_guest_base(cli)
    return cli


@pytest.fixture()
def dining(cli: Cli) -> Cli:
    """The Summit House dining base (dining_support)."""
    from dining_support import seed_dining_base

    seed_dining_base(cli)
    return cli


@pytest.fixture()
def parking(cli: Cli) -> Cli:
    """The Lot A parking base (parking_support)."""
    from parking_support import seed_parking_base

    seed_parking_base(cli)
    return cli
