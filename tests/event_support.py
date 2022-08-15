"""Seed helpers for the event tests: one hill, one race, ready racers."""

from __future__ import annotations

from typing import Any

from conftest import Cli, flags, seed_member, seed_zone

STARTS = "2026-02-14T09:00:00"
ENDS = "2026-02-14T12:00:00"
ENTERED_ON = "2026-02-01"
CHECKIN_AT = "2026-02-14T08:15:00"
RESULT_AT = "2026-02-14T10:30:00"


def event_ok(cli: Cli, *args: str) -> Any:
    return cli.ok("event", *args)


def event_error(cli: Cli, expected: str, *args: str, exit_code: int = 1) -> None:
    assert cli.error("event", *args, exit_code=exit_code) == expected


def seed_event_base(cli: Cli) -> None:
    seed_zone(cli)
    for code in ("M-01", "M-02", "M-03"):
        seed_member(cli, code, certs=())


def add_event(cli: Cli, code: str = "RACE-01", **overrides: str | None) -> Any:
    values: dict[str, str | bool | None] = {
        "name": f"Event {code}",
        "kind": "race",
        "zone": "T-01",
        "starts_at": STARTS,
        "ends_at": ENDS,
        "entry_fee_cents": "2500",
        "capacity": "3",
        "course_name": "North Face GS",
        "course_length_m": "1200",
        "course_vertical_m": "320",
        **overrides,
    }
    return event_ok(cli, "add", code, *flags(**values))


def assign_required(cli: Cli, code: str = "RACE-01") -> None:
    event_ok(cli, "official-assign", "--event", code, "--member", "M-01", "--role", "course_setter")
    event_ok(cli, "official-assign", "--event", code, "--member", "M-02", "--role", "safety_lead")


def open_event(cli: Cli, code: str = "RACE-01", **overrides: str | None) -> Any:
    add_event(cli, code, **overrides)
    assign_required(cli, code)
    return event_ok(cli, "status", code, "open")


def enter(cli: Cli, code: str, name: str, birth: str, sex: str, **extra: str) -> Any:
    values: dict[str, str | bool | None] = {
        "event": extra.pop("event", "RACE-01"),
        "entrant": name,
        "birth_date": birth,
        "sex": sex,
        "entered_on": ENTERED_ON,
        **extra,
    }
    return event_ok(cli, "entry-add", code, *flags(**values))


def check_in(cli: Cli, code: str, bib: str) -> Any:
    return event_ok(cli, "check-in", code, "--bib", bib, "--at", CHECKIN_AT)


def start_event(cli: Cli, code: str = "RACE-01") -> Any:
    return event_ok(cli, "status", code, "running")


def record(cli: Cli, entry: str, outcome: str, finish_ms: str | None = None) -> Any:
    values: dict[str, str | bool | None] = {
        "entry": entry,
        "outcome": outcome,
        "finish_time_ms": finish_ms,
        "at": RESULT_AT,
    }
    return event_ok(cli, "result-record", *flags(**values))


def raced_field(cli: Cli) -> None:
    """RACE-01 running: three checked in, one entered (DNS material)."""
    open_event(cli, capacity="4")
    enter(cli, "ENT-01", "Ana Senior", "1990-05-01", "female")
    enter(cli, "ENT-02", "Ben Senior", "1988-05-01", "male")
    enter(cli, "ENT-03", "Cid Senior", "1992-05-01", "female")
    enter(cli, "ENT-04", "Dee Senior", "1991-05-01", "female")
    check_in(cli, "ENT-01", "11")
    check_in(cli, "ENT-02", "12")
    check_in(cli, "ENT-03", "13")
    start_event(cli)
