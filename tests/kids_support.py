"""Shared seed builders for the kids club test suites.

The base club has a lodge zone, a lead carer (first aid plus
advanced medical) and an assistant (first aid), the Cubs
preschool room for sixteen, and a full day at 10,000 cents from
09:00 to 17:00 with a 500-cent late fee per started 15 minutes,
on 10 January 2026. The default child, born 15 June 2021, is
exactly 54 months that day: preschool band, inside the programme
bounds, with sibling and late arithmetic on round cents.
"""

from __future__ import annotations

from cli_support import validation_error
from conftest import Cli, flag_values, flags, leaf_helpers, seed_member
from tour_support import as_dict, as_list

__all__ = ["as_dict", "as_list"]

DAY = "2026-01-10"
LEAD_CERTS = ("first_aid", "advanced_medical")
ASSISTANT_CERTS = ("first_aid",)


def seed_carer_member(cli: Cli, code: str = "M-01", **kwargs: object) -> None:
    certs = kwargs.pop("certs", LEAD_CERTS if code == "M-01" else ASSISTANT_CERTS)
    seed_member(cli, code, certs=certs, **kwargs)  # type: ignore[arg-type]


def seed_zone(cli: Cli) -> None:
    cli.ok("zone", "add", "LODGE", "--name", "Lodge", "--kind", "building")


def room_flags(**overrides: str | None) -> tuple[str, ...]:
    defaults = flag_values(name="Cubs Room", zone="LODGE", age_band="preschool", capacity="16")
    return flags(**{**defaults, **overrides})


def seed_room(cli: Cli, code: str = "CUBS", **overrides: str | None) -> object:
    overrides.setdefault("name", f"Room {code}")
    return cli.ok("kids", "room-add", code, *room_flags(**overrides))


def programme_flags(**overrides: str | None) -> tuple[str, ...]:
    defaults = flag_values(
        name="Full Day",
        kind="full_day",
        price_cents="10000",
        min_age_months="36",
        max_age_months="71",
        start_minute="540",
        end_minute="1020",
        late_fee_cents="500",
    )
    return flags(**{**defaults, **overrides})


def seed_programme(cli: Cli, code: str = "FULL", **overrides: str | None) -> object:
    overrides.setdefault("name", f"Programme {code}")
    return cli.ok("kids", "programme-add", code, *programme_flags(**overrides))


def enrolment_flags(**overrides: str | bool | None) -> tuple[str, ...]:
    defaults = flag_values(
        programme="FULL",
        room="CUBS",
        child="Mia Rey",
        birth_date="2021-06-15",
        session_date=DAY,
        guardian="Ana Rey",
    )
    return flags(**{**defaults, **overrides})


def seed_enrolment(cli: Cli, code: str = "ENR-01", **overrides: str | bool | None) -> object:
    return cli.ok("kids", "enrolment-add", code, *enrolment_flags(**overrides))


def assign_carer(
    cli: Cli,
    member: str = "M-01",
    *,
    room: str = "CUBS",
    role: str = "lead",
    at: str = f"{DAY}T08:30",
) -> object:
    return cli.ok(
        "kids",
        "carer-assign",
        *flags(room=room, member=member, role=role, duty_date=DAY, at=at),
    )


def seed_kids_base(cli: Cli) -> None:
    """Zone, lead and assistant members, Cubs room, full-day programme."""
    seed_zone(cli)
    seed_carer_member(cli, "M-01")
    seed_carer_member(cli, "M-02")
    seed_room(cli, name="Cubs Room")
    seed_programme(cli, name="Full Day")


def open_room(cli: Cli, room: str = "CUBS") -> object:
    """Assign the lead and open the room for the session day."""
    assign_carer(cli, room=room)
    return cli.ok("kids", "room-status", room, "open", "--on", DAY)


def check_in(cli: Cli, code: str = "ENR-01", at: str = f"{DAY}T09:05") -> object:
    return cli.ok("kids", "check-in", code, "--at", at)


def seed_incident(cli: Cli, code: str = "KINC-01", **overrides: str | bool | None) -> object:
    defaults = flag_values(
        enrolment="ENR-01",
        kind="illness",
        severity="minor",
        description="Fever at lunch",
        occurred_at=f"{DAY}T12:00",
    )
    return cli.ok("kids", "incident-add", code, *flags(**{**defaults, **overrides}))


kids_ok, kids_error, kids_answer = leaf_helpers("kids")
kids_validation_error = validation_error(kids_error)


def enrol_error(cli: Cli, expected: str, code: str, **overrides: str | bool | None) -> None:
    """An enrolment-add refusal on the default flags plus overrides."""
    assert cli.error("kids", "enrolment-add", code, *enrolment_flags(**overrides)) == expected


def programme_error(cli: Cli, expected: str, code: str, **overrides: str | None) -> None:
    """A programme-add refusal (exit 2) on defaults plus overrides."""
    error = cli.validation_error("kids", "programme-add", code, *programme_flags(**overrides))
    assert error == expected


def carer_error(cli: Cli, expected: str, member: str, role: str, room: str = "CUBS") -> None:
    """A carer-assign refusal for one member, role, and room."""
    error = cli.error(
        "kids",
        "carer-assign",
        *flags(room=room, member=member, role=role, duty_date=DAY, at=f"{DAY}T08:30"),
    )
    assert error == expected


def add_pickup(cli: Cli, name: str = "Gran Rey", **overrides: str) -> object:
    values: dict[str, str] = {"enrolment": "ENR-01", "name": name}
    values.update(overrides)
    return kids_ok(cli, "pickup-add", **values)


def remove_pickup(cli: Cli, name: str = "Gran Rey", reason: str = "moved away") -> object:
    return kids_ok(cli, "pickup-remove", enrolment="ENR-01", name=name, reason=reason)
