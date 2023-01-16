"""Shared seed builders for the spa test suites.

The base centre has one qualified therapist (member M-01,
massage and facial, 15 turnaround minutes) on shift 08:00 to
16:00 on 10 January 2026, an open quiet treatment room for two,
and a 60-minute massage at 9,999 cents contraindicated in
pregnancy and hypertension. Prices are chosen so member,
package, cancellation, and no-show arithmetic lands on exact,
checkable cents.
"""

from __future__ import annotations

from cli_support import validation_error
from conftest import Cli, area_helpers, coded_seed, flags, seed_member
from tour_support import as_dict, as_list

DAY = "2026-01-10"
__all__ = ["DAY", "as_dict", "as_list"]

seed_room = coded_seed(
    "spa", "room-add", "RM-01", name="Room {code}", zone="quiet", kind="treatment", capacity="2"
)
seed_treatment = coded_seed(
    "spa",
    "treatment-add",
    "MASS60",
    name="Treatment {code}",
    kind="massage",
    duration_minutes="60",
    price_cents="9999",
    qualification="massage",
    contraindications="pregnancy,hypertension",
)
seed_therapist = coded_seed(
    "spa",
    "therapist-add",
    "TH-01",
    member="M-01",
    qualifications="massage,facial",
    turnaround_minutes="15",
)
seed_shift = coded_seed(
    "spa", "shift-add", "SH-01", therapist="TH-01", starts_at=f"{DAY}T08:00", ends_at=f"{DAY}T16:00"
)
seed_booking = coded_seed(
    "spa",
    "booking-add",
    "BK-01",
    treatment="MASS60",
    room="RM-01",
    therapist="TH-01",
    guest="Ana Rey",
    starts_at=f"{DAY}T09:00",
)
seed_package = coded_seed(
    "spa",
    "package-add",
    "PK-01",
    guest="Ana Rey",
    sessions_total="5",
    price_cents="40000",
    expires_on="2026-06-30",
    treatment="MASS60",
    purchased_on="2026-01-01",
)

spa_ok, spa_error, spa_answer, _ = area_helpers("spa")
spa_validation_error = validation_error(spa_error)


def open_room(cli: Cli, code: str = "RM-01", **overrides: str) -> object:
    seed_room(cli, code, **overrides)
    return spa_ok(cli, "room-update", code, "--status", "open")


def seed_spa_base(cli: Cli) -> None:
    """Therapist, shift, open room, and the 9,999-cent massage."""
    seed_member(cli, certs=())
    seed_therapist(cli)
    seed_shift(cli)
    open_room(cli)
    seed_treatment(cli)


def confirm_booking(cli: Cli, code: str = "BK-01") -> object:
    return spa_ok(cli, "booking-status", code, "confirmed")


def booking_error(cli: Cli, expected: str, code: str = "BK-01", **overrides: str | bool) -> None:
    """A refused booking-add with the base slot, overrides winning."""
    exit_code = overrides.pop("exit_code", 1)
    values: dict[str, str | bool | None] = {
        "treatment": "MASS60",
        "room": "RM-01",
        "therapist": "TH-01",
        "guest": "Ana Rey",
        "starts_at": f"{DAY}T09:00",
    }
    values.update(overrides)
    spa_error(cli, expected, "booking-add", code, *flags(**values), exit_code=int(exit_code))  # type: ignore[arg-type]


def cancel_booking(cli: Cli, code: str, at: str, reason: str = "plans changed") -> object:
    return spa_ok(cli, "booking-status", code, "cancelled", "--reason", reason, "--at", at)


def water_check(
    cli: Cli, chlorine: str = "20", ph: str = "74", at: str = f"{DAY}T07:00", **extra: str
) -> object:
    values: dict[str, str | bool | None] = {
        "room": "POOL-01",
        "chlorine_x10": chlorine,
        "ph_x10": ph,
        "at": at,
    }
    values.update(extra)
    return spa_ok(cli, "water-check-add", *flags(**values))


def add_addon(cli: Cli, name: str, price: str, **extra: str) -> object:
    values: dict[str, str | bool | None] = {
        "booking": "BK-01",
        "name": name,
        "unit_price_cents": price,
    }
    values.update(extra)
    return spa_ok(cli, "addon-add", *flags(**values))


def flag_error(
    cli: Cli, expected: str, leaf: str, code: str | None = None, exit_code: int = 1, **kw: str
) -> None:
    """A refused spa leaf stated as flag keywords, not raw argv."""
    args = (code,) if code else ()
    spa_error(cli, expected, leaf, *args, *flags(**kw), exit_code=exit_code)


def seed_hydro(cli: Cli) -> object:
    """A 30-minute hydro treatment the base therapist may give."""
    return seed_treatment(
        cli,
        "HYDRO30",
        kind="hydro",
        duration_minutes="30",
        price_cents="5000",
        qualification="massage",
        contraindications="heart_condition",
    )


def _refused(leaf: str, defaults: dict[str, str]):  # type: ignore[no-untyped-def]
    """A refused-leaf helper stating only what differs from a seed."""

    def refused(cli: Cli, expected: str, code: str, exit_code: int = 1, **kw: str) -> None:
        spa_error(cli, expected, leaf, code, *flags(**{**defaults, **kw}), exit_code=exit_code)

    return refused


room_refused = _refused(
    "room-add", {"name": "Room", "zone": "quiet", "kind": "treatment", "capacity": "2"}
)
treatment_refused = _refused(
    "treatment-add",
    {
        "name": "Bad",
        "kind": "massage",
        "duration_minutes": "60",
        "price_cents": "100",
        "qualification": "massage",
    },
)
therapist_refused = _refused("therapist-add", {"member": "M-01", "qualifications": "nail"})
shift_refused = _refused(
    "shift-add",
    {"therapist": "TH-01", "starts_at": f"{DAY}T15:59", "ends_at": f"{DAY}T20:00"},
)
