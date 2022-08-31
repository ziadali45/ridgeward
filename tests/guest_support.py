"""Shared seed builders for the guest-services test suites.

Found property and feedback are received in January 2026 so every
retention and SLA deadline is exact and in the past; accessibility
windows and group visits sit in January 2027 so they are upcoming
whenever the suite runs.
"""

from __future__ import annotations

import pytest

from conftest import Cli, answer, flags, seed_member, seed_zone

FOUND_AT = "2026-01-01T10:00"
RECEIVED_AT = "2026-01-10T09:00"
ACCESS_START = "2027-01-10T09:00"
ACCESS_END = "2027-01-10T11:00"
VISIT_ON = "2027-01-15"


@pytest.fixture()
def guest_cli(cli: Cli) -> Cli:
    """A CLI runner on the seeded guest-services resort."""
    seed_guest_base(cli)
    return cli


def seed_guest_base(cli: Cli) -> None:
    """Lodge zone, guide member M-01, and one sit-ski fleet item."""
    seed_zone(cli, "LODGE-01", kind="building")
    seed_member(cli, certs=())
    cli.ok(
        "school",
        "item-add",
        "SITSKI-01",
        *flags(kind="skis", size="160", daily_rate_cents="5000"),
    )


def guest_ok(cli: Cli, leaf: str, *args: str) -> object:
    return cli.ok("guest", leaf, *args)


def guest_answer(cli: Cli, expected: int, leaf: str, *args: str) -> object:
    return answer(cli, expected, "guest", leaf, *args)


def guest_error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
    """One guest command must fail with exactly this stable code."""
    assert cli.error("guest", *args, exit_code=exit_code) == expected


def seed_lost(cli: Cli, code: str = "LF-01", **overrides: str | None) -> object:
    defaults: dict[str, str | None] = {
        "kind": "phone",
        "description": "Black phone in a cracked case",
        "detail": "Lock screen shows a red gondola",
        "zone": "LODGE-01",
        "storage": "Front desk safe",
        "found_at": FOUND_AT,
    }
    return cli.ok("guest", "lost-add", code, *flags(**{**defaults, **overrides}))


def seed_feedback(cli: Cli, code: str = "FB-01", **overrides: str | None) -> object:
    defaults: dict[str, str | None] = {
        "channel": "email",
        "category": "lifts",
        "severity": "critical",
        "guest": "Ana Rey",
        "summary": "Chairlift stopped for forty minutes",
        "received_at": RECEIVED_AT,
    }
    return cli.ok("guest", "feedback-add", code, *flags(**{**defaults, **overrides}))


def seed_access(cli: Cli, code: str = "AC-01", **overrides: str | None) -> object:
    defaults: dict[str, str | None] = {
        "guest": "Ben Osei",
        "kind": "adaptive_lesson",
        "starts_at": ACCESS_START,
        "ends_at": ACCESS_END,
    }
    return cli.ok("guest", "access-add", code, *flags(**{**defaults, **overrides}))


def seed_group(cli: Cli, code: str = "GRP-01", **overrides: str | None) -> object:
    defaults: dict[str, str | None] = {
        "kind": "school",
        "name": "Ridgeview Primary",
        "contact": "Ms Hart",
        "visit_on": VISIT_ON,
        "headcount": "21",
        "chaperone_count": "2",
        "lunch_per_person_cents": "1200",
        "equipment_per_person_cents": "800",
    }
    return cli.ok("guest", "group-add", code, *flags(**{**defaults, **overrides}))


def seed_glove(cli: Cli, code: str = "LF-02", **overrides: str | None) -> object:
    """The single red glove in bin 3, found with the phone."""
    defaults: dict[str, str | None] = {
        "kind": "glove",
        "description": "Single red glove",
        "detail": "Torn thumb seam",
        "storage": "Lost property bin 3",
    }
    return seed_lost(cli, code, **{**defaults, **overrides})


def seed_sit_ski(cli: Cli, code: str, **overrides: str | None) -> object:
    """A sit-ski request holding the seeded fleet item."""
    defaults: dict[str, str | None] = {"kind": "sit_ski", "equipment": "SITSKI-01"}
    return seed_access(cli, code, **{**defaults, **overrides})


def respond(cli: Cli, code: str, at: str, text: str = "We called the guest") -> object:
    return guest_ok(cli, "feedback-respond", code, *flags(response=text, at=at))


def close_scored(cli: Cli, code: str, at: str, score: str) -> object:
    return guest_ok(cli, "feedback-close", code, *flags(at=at, satisfaction_score=score))
