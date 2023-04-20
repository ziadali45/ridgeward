"""Shared seed builders for the lodge test suites.

The base lodge has one open property, a queen double room
type at 9,999 cents a night for two guests, and two dirty
rooms on floor 1. Prices are chosen so season, deposit,
cancellation, early, and late arithmetic lands on exact,
checkable cents: two base nights total 19,998 and the 25
percent deposit due is 5,000 (4,999.5 rounded half up).
"""

from __future__ import annotations

from cli_support import validation_error
from conftest import Cli, area_helpers, coded_seed, flags

DAY = "2026-01-10"
__all__ = ["DAY"]

seed_property = coded_seed(
    "lodge", "property-add", "PROP-01", name="Alpine Lodge {code}", kind="lodge"
)
seed_room_type = coded_seed(
    "lodge",
    "room-type-add",
    "DBL",
    property="PROP-01",
    name="Queen Double {code}",
    capacity="2",
    base_rate_cents="9999",
    bed_kind="queen",
)
seed_room = coded_seed(
    "lodge",
    "room-add",
    "RM-101",
    property="PROP-01",
    room_type="DBL",
    floor="1",
    features="ensuite,mountain_view",
)
seed_season = coded_seed(
    "lodge",
    "season-add",
    "PEAK",
    room_type="DBL",
    name="Peak {code}",
    starts_on="2026-01-11",
    ends_on="2026-01-11",
    multiplier_bps="15000",
)
seed_reservation = coded_seed(
    "lodge",
    "reservation-add",
    "RES-01",
    room_type="DBL",
    guest="Ana Rey",
    check_in_on=DAY,
    check_out_on="2026-01-12",
    party_size="2",
    deposit_cents="5000",
)
seed_task = coded_seed(
    "lodge",
    "housekeeping-add",
    "HK-01",
    room="RM-101",
    kind="turnover",
    due_on="2026-01-09",
    estimated_minutes="45",
)

lodge_ok, lodge_error, lodge_answer, _ = area_helpers("lodge")
lodge_validation_error = validation_error(lodge_error)


def seed_lodge_base(cli: Cli) -> None:
    """One open property, the queen double type, two dirty rooms."""
    seed_property(cli)
    seed_room_type(cli)
    seed_room(cli)
    seed_room(cli, "RM-102", features="ensuite")


def ready_room(cli: Cli, code: str = "RM-101", task: str | None = None) -> object:
    """Earn a room its ready status through inspected cleaning."""
    task_code = task or f"HK-{code}"
    seed_task(cli, task_code, room=code)
    lodge_ok(cli, "housekeeping-status", task_code, "in_progress", "--at", f"{DAY}T08:00")
    clean_task(cli, task_code, at=f"{DAY}T08:35")
    return lodge_ok(cli, "housekeeping-status", task_code, "inspected", "--at", f"{DAY}T08:40")


def confirm(cli: Cli, code: str = "RES-01") -> object:
    return lodge_ok(cli, "reservation-status", code, "confirmed")


def check_in(
    cli: Cli, code: str = "RES-01", room: str = "RM-101", at: str = f"{DAY}T15:00"
) -> object:
    return lodge_ok(cli, "reservation-checkin", code, "--room", room, "--at", at)


def flag_error(
    cli: Cli, expected: str, leaf: str, code: str | None = None, exit_code: int = 1, **kw: str
) -> None:
    """A refused lodge leaf stated as flag keywords, not raw argv."""
    args = (code,) if code else ()
    lodge_error(cli, expected, leaf, *args, *flags(**kw), exit_code=exit_code)


def _refused(leaf: str, defaults: dict[str, str]):  # type: ignore[no-untyped-def]
    """A refused-leaf helper stating only what differs from a seed."""

    def refused(cli: Cli, expected: str, code: str, exit_code: int = 1, **kw: str) -> None:
        lodge_error(cli, expected, leaf, code, *flags(**{**defaults, **kw}), exit_code=exit_code)

    return refused


property_refused = _refused("property-add", {"name": "Other", "kind": "hotel"})
room_type_refused = _refused(
    "room-type-add",
    {
        "property": "PROP-01",
        "name": "Bad",
        "capacity": "2",
        "base_rate_cents": "100",
        "bed_kind": "queen",
    },
)
room_refused = _refused("room-add", {"property": "PROP-01", "room_type": "DBL", "floor": "1"})
season_refused = _refused(
    "season-add",
    {
        "room_type": "DBL",
        "name": "Bad",
        "starts_on": "2026-02-01",
        "ends_on": "2026-02-02",
        "multiplier_bps": "12000",
    },
)
reservation_refused = _refused(
    "reservation-add",
    {"room_type": "DBL", "guest": "Ana Rey", "check_in_on": DAY, "check_out_on": "2026-01-12"},
)
task_refused = _refused(
    "housekeeping-add", {"room": "RM-101", "kind": "turnover", "due_on": "2026-01-09"}
)


def pay_reservation(
    cli: Cli, amount_cents: str, *, code: str = "RES-01", method: str = "card"
) -> object:
    """Pay a reservation folio/deposit by card unless stated."""
    return lodge_ok(
        cli, "payment-add", *flags(reservation=code, method=method, amount_cents=amount_cents)
    )


def cancel_reservation(cli: Cli, code: str, *, at: str, reason: str = "plans changed") -> object:
    return lodge_ok(cli, "reservation-status", code, "cancelled", "--reason", reason, "--at", at)


def clean_task(cli: Cli, code: str = "HK-01", *, at: str, actual_minutes: str = "35") -> object:
    return lodge_ok(
        cli,
        "housekeeping-status",
        code,
        "cleaned",
        "--at",
        at,
        "--actual-minutes",
        actual_minutes,
    )
