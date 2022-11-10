"""Kids rooms and programmes: band ceilings, earned opening, windows."""

from __future__ import annotations

from conftest import Cli
from kids_support import (
    DAY,
    as_dict,
    as_list,
    assign_carer,
    kids_error,
    kids_ok,
    seed_enrolment,
    seed_programme,
    seed_room,
)


def test_room_starts_closed_with_band_ratio(kids_cli: Cli) -> None:
    rooms = as_list(kids_ok(kids_cli, "room-list"))
    assert len(rooms) == 1
    room = rooms[0]
    assert room["code"] == "CUBS"
    assert room["status"] == "closed"
    assert room["zone_code"] == "LODGE"
    assert room["capacity"] == 16
    assert room["max_capacity"] == 24
    assert room["ratio_children_per_carer"] == 8
    assert room["present_children"] == 0
    assert room["live_enrolments"] == 0


def test_room_capacity_capped_by_age_band(kids_cli: Cli) -> None:
    # Infant rooms hold at most 9; 10 is refused, 9 lands.
    kids_error(
        kids_cli,
        "out_of_range",
        "room-add",
        "BABIES",
        exit_code=2,
        name="Babies",
        zone="LODGE",
        age_band="infant",
        capacity="10",
    )
    room = as_dict(seed_room(kids_cli, "BABIES", name="Babies", age_band="infant", capacity="9"))
    assert room["max_capacity"] == 9
    assert room["ratio_children_per_carer"] == 3
    kids_error(
        kids_cli,
        "duplicate_room_code",
        "room-add",
        "CUBS",
        name="Again",
        zone="LODGE",
        age_band="junior",
        capacity="20",
    )
    kids_error(
        kids_cli,
        "zone_not_found",
        "room-add",
        "NEW",
        name="New",
        zone="NOPE",
        age_band="junior",
        capacity="20",
    )


def _open_error(cli: Cli, expected: str, exit_code: int = 1) -> None:
    code = cli.error("kids", "room-status", "CUBS", "open", "--on", DAY, exit_code=exit_code)
    assert code == expected


def test_opening_requires_ratio_carers_present(kids_cli: Cli) -> None:
    seed_enrolment(kids_cli)
    # Nobody signed in: opening is refused, however valid the room.
    _open_error(kids_cli, "ratio_not_met")
    # An assistant alone is not cover: a lead must be present.
    assign_carer(kids_cli, "M-02", role="assistant")
    _open_error(kids_cli, "ratio_not_met")
    assign_carer(kids_cli, "M-01", role="lead")
    room = as_dict(kids_cli.ok("kids", "room-status", "CUBS", "open", "--on", DAY))
    assert room["status"] == "open"
    _open_error(kids_cli, "no_changes", exit_code=2)


def test_opening_counts_enrolled_children(kids_cli: Cli) -> None:
    # Nine preschoolers need two carers at 8 per carer.
    for index in range(9):
        seed_enrolment(
            kids_cli,
            f"ENR-{index:02d}",
            child=f"Child {index}",
            guardian=f"Guardian {index}",
        )
    assign_carer(kids_cli, "M-01", role="lead")
    _open_error(kids_cli, "ratio_not_met")
    assign_carer(kids_cli, "M-02", role="assistant")
    room = as_dict(kids_cli.ok("kids", "room-status", "CUBS", "open", "--on", DAY))
    assert room["status"] == "open"
    assert room["live_enrolments"] == 9


def test_room_maintenance_needs_reason_and_transition(kids_cli: Cli) -> None:
    assert (
        kids_cli.error("kids", "room-status", "CUBS", "maintenance", exit_code=2)
        == "reason_required"
    )
    room = as_dict(
        kids_cli.ok("kids", "room-status", "CUBS", "maintenance", "--reason", "deep clean")
    )
    assert room["status"] == "maintenance"
    assert room["status_reason"] == "deep clean"
    # Maintenance returns through closed; it cannot open directly.
    _open_error(kids_cli, "invalid_state_transition")
    room = as_dict(kids_cli.ok("kids", "room-status", "CUBS", "closed"))
    assert room["status"] == "closed"


def test_room_resize_cannot_strand_enrolled(kids_cli: Cli) -> None:
    for index in range(3):
        seed_enrolment(
            kids_cli, f"ENR-{index}", child=f"Child {index}", guardian=f"Guardian {index}"
        )
    kids_error(kids_cli, "capacity_below_enrolled", "room-update", "CUBS", capacity="2")
    kids_error(kids_cli, "out_of_range", "room-update", "CUBS", exit_code=2, capacity="25")
    room = as_dict(kids_ok(kids_cli, "room-update", "CUBS", capacity="3"))
    assert room["capacity"] == 3


def test_programme_window_must_match_kind(kids_cli: Cli) -> None:
    programmes = as_list(kids_ok(kids_cli, "programme-list"))
    assert programmes[0]["duration_minutes"] == 480
    assert programmes[0]["price_cents"] == 10000
    # A 240-minute "full day" and a 480-minute "half day" both refuse.
    kids_error(
        kids_cli,
        "session_window_invalid",
        "programme-add",
        "SHORT",
        exit_code=2,
        name="Short",
        kind="full_day",
        price_cents="5000",
        min_age_months="36",
        max_age_months="71",
        start_minute="540",
        end_minute="780",
    )
    kids_error(
        kids_cli,
        "session_window_invalid",
        "programme-add",
        "LONG",
        exit_code=2,
        name="Long",
        kind="half_day",
        price_cents="5000",
        min_age_months="36",
        max_age_months="71",
        start_minute="540",
        end_minute="1020",
    )
    half = as_dict(
        seed_programme(
            kids_cli,
            "HALF",
            name="Half Day",
            kind="half_day",
            price_cents="6000",
            end_minute="780",
        )
    )
    assert half["duration_minutes"] == 240


def test_programme_age_bounds_and_retirement(kids_cli: Cli) -> None:
    kids_error(
        kids_cli,
        "age_bounds_invalid",
        "programme-add",
        "BAD",
        exit_code=2,
        name="Bad",
        kind="half_day",
        price_cents="100",
        min_age_months="60",
        max_age_months="36",
        start_minute="540",
        end_minute="780",
    )
    updated = as_dict(kids_ok(kids_cli, "programme-update", "FULL", price_cents="11000"))
    assert updated["price_cents"] == 11000
    retired = as_dict(kids_ok(kids_cli, "programme-update", "FULL", status="retired"))
    assert retired["status"] == "retired"
    kids_error(kids_cli, "invalid_state_transition", "programme-update", "FULL", status="active")
    kids_error(kids_cli, "programme_retired", "enrolment-add", "ENR-01", **_enrol_flags())


def _enrol_flags() -> dict[str, str]:
    return {
        "programme": "FULL",
        "room": "CUBS",
        "child": "Mia Rey",
        "birth_date": "2021-06-15",
        "session_date": DAY,
        "guardian": "Ana Rey",
    }
