"""Parking entries: occupancy, space kinds, exact-cent exits."""

from __future__ import annotations

from conftest import Cli, flags
from parking_support import (
    DAY,
    exit_at,
    parking_answer,
    parking_error,
    parking_ok,
    seed_entry,
    seed_lot,
    seed_lot_b,
    seed_permit,
)


def test_hourly_exit_charges_started_hours_past_grace(parking: Cli) -> None:
    seed_entry(parking)
    # 08:00 -> 10:10 is 130 minutes; 15 grace leaves 115 billable,
    # two started hours at 500 cents.
    exited = exit_at(parking, "ENT-01", f"{DAY}T10:10")
    assert exited["duration_minutes"] == 130
    assert exited["base_cents"] == 1000
    assert exited["overstay_cents"] == 0
    assert exited["fee_cents"] == 1000
    assert exited["permit_covered"] is False
    # Inside the grace window the stay is free.
    seed_entry(parking, "ENT-02", plate="ZZ111", entered_at=f"{DAY}T11:00")
    free = exit_at(parking, "ENT-02", f"{DAY}T11:15")
    assert free["fee_cents"] == 0
    # One minute past grace starts the first paid hour.
    seed_entry(parking, "ENT-03", plate="ZZ222", entered_at=f"{DAY}T12:00")
    started = exit_at(parking, "ENT-03", f"{DAY}T12:16")
    assert started["base_cents"] == 500


def test_permit_covers_base_but_not_overstay(parking: Cli) -> None:
    seed_permit(parking)
    entry = seed_entry(parking, plate="AB123")
    assert entry["permit_code"] == "PER-01"
    assert entry["permit_covered"] is True
    # 08:00 -> 17:30 is 570 minutes: 90 past the 480 max stay, two
    # started overstay hours at 1000 cents, no hourly base.
    exited = exit_at(parking, "ENT-01", f"{DAY}T17:30")
    assert exited["base_cents"] == 0
    assert exited["overstay_minutes"] == 90
    assert exited["overstay_hours"] == 2
    assert exited["overstay_cents"] == 2000
    assert exited["fee_cents"] == 2000


def test_permit_outside_validity_or_lot_does_not_cover(parking: Cli) -> None:
    seed_permit(parking)
    seed_lot_b(parking)
    seed_permit(
        parking,
        "PER-02",
        plate="CD456",
        lot="LOT-B",
        valid_from="2026-01-01",
        valid_until="2026-03-31",
        price_cents="8000",
    )
    # The day before PER-01 opens, its plate pays like anyone else.
    early = seed_entry(parking, plate="AB123", entered_at="2026-01-09T08:00")
    assert early["permit_code"] is None
    # A LOT-B permit does not cover a LOT-A entry.
    wrong_lot = seed_entry(parking, "ENT-02", plate="CD456", entered_at=f"{DAY}T08:05")
    assert wrong_lot["permit_code"] is None
    right_lot = seed_entry(parking, "ENT-03", lot="LOT-B", plate="EF789", entered_at=f"{DAY}T08:10")
    assert right_lot["permit_code"] is None
    exit_at(parking, "ENT-02", f"{DAY}T09:05")
    covered = seed_entry(parking, "ENT-04", lot="LOT-B", plate="CD456", entered_at=f"{DAY}T09:10")
    assert covered["permit_code"] == "PER-02"


def test_lost_ticket_replaces_base_and_keeps_overstay(parking: Cli) -> None:
    seed_entry(parking)
    # Nine hours: base would be 9 started hours, but the lost
    # ticket flat fee replaces it; 60 overstay minutes still stand.
    exited = parking_ok(
        parking, "entry-exit", "ENT-01", "--exited-at", f"{DAY}T17:00", "--lost-ticket"
    )
    assert exited["lost_ticket"] is True
    assert exited["base_cents"] == 0
    assert exited["lost_ticket_cents"] == 7500
    assert exited["overstay_minutes"] == 60
    assert exited["overstay_cents"] == 1000
    assert exited["fee_cents"] == 8500


def test_full_is_derived_from_occupancy_and_space_kind(parking: Cli) -> None:
    seed_lot(
        parking,
        "LOT-S",
        capacity="3",
        ev_spaces="1",
        accessible_spaces="1",
        hourly_cents="0",
        max_stay_minutes="0",
    )
    seed_entry(parking, "ENT-S1", lot="LOT-S", plate="AA101")
    # Standard space taken; EV and accessible bays do not absorb it.
    parking_error(
        parking,
        "standard_spaces_full",
        "entry-add",
        "ENT-S2",
        *flags(lot="LOT-S", plate="AA202", entered_at=f"{DAY}T08:05"),
    )
    seed_entry(
        parking, "ENT-S2", lot="LOT-S", plate="AA202", space_kind="ev", entered_at=f"{DAY}T08:05"
    )
    seed_entry(
        parking,
        "ENT-S3",
        lot="LOT-S",
        plate="AA303",
        space_kind="accessible",
        entered_at=f"{DAY}T08:10",
    )
    lot = parking_ok(parking, "lot-show", "LOT-S")
    assert lot["occupancy"] == 3
    assert lot["is_full"] is True
    assert lot["free_spaces"] == 0
    assert lot["occupancy_pct_x10"] == 1000
    assert len(lot["entries_inside"]) == 3
    parking_error(
        parking,
        "lot_full",
        "entry-add",
        "ENT-S4",
        *flags(lot="LOT-S", plate="AA404", space_kind="ev", entered_at=f"{DAY}T08:15"),
    )
    full = parking_answer(parking, 1, "lot-list", "--full-only")
    assert [row["code"] for row in full] == ["LOT-S"]
    # An exit un-fills the lot the moment it lands.
    exit_at(parking, "ENT-S2", f"{DAY}T09:00")
    assert parking_ok(parking, "lot-show", "LOT-S")["is_full"] is False
    assert parking_answer(parking, 0, "lot-list", "--full-only") == []


def test_entry_refusals_and_exit_state(parking: Cli) -> None:
    seed_entry(parking)
    parking_error(
        parking,
        "vehicle_already_inside",
        "entry-add",
        "ENT-02",
        *flags(lot="LOT-A", plate="xy 987", entered_at=f"{DAY}T08:30"),
    )
    parking_ok(parking, "lot-update", "LOT-A", "--status", "closed")
    parking_error(
        parking,
        "lot_not_open",
        "entry-add",
        "ENT-02",
        *flags(lot="LOT-A", plate="ZZ333", entered_at=f"{DAY}T08:30"),
    )
    # Closing never traps a car already inside.
    exited = exit_at(parking, "ENT-01", f"{DAY}T09:00")
    assert exited["fee_cents"] == 500
    parking_error(
        parking, "invalid_state_transition", "entry-exit", "ENT-01", "--exited-at", f"{DAY}T10:00"
    )
    seed_lot_b(parking)
    seed_entry(parking, "ENT-03", lot="LOT-B", plate="ZZ444", entered_at=f"{DAY}T09:00")
    parking_error(
        parking,
        "invalid_exit_time",
        "entry-exit",
        "ENT-03",
        "--exited-at",
        f"{DAY}T08:00",
        exit_code=2,
    )
    inside = parking_ok(parking, "entry-list", "--status", "inside")
    assert [row["code"] for row in inside] == ["ENT-03"]


def test_capacity_cannot_shrink_below_occupancy(parking: Cli) -> None:
    seed_entry(parking, space_kind="ev")
    seed_entry(parking, "ENT-02", plate="ZZ555", space_kind="ev", entered_at=f"{DAY}T08:05")
    parking_error(parking, "capacity_below_occupancy", "lot-update", "LOT-A", "--ev-spaces", "1")
    parking_error(parking, "capacity_below_occupancy", "lot-update", "LOT-A", "--capacity", "1")
    # Growing is always fine, and occupancy counts both EV cars.
    grown = parking_ok(parking, "lot-update", "LOT-A", "--capacity", "12")
    assert grown["occupancy"] == 2
    assert grown["ev_inside"] == 2
    assert grown["ev_free"] == 0
    assert grown["occupancy_pct_x10"] == 167


def test_entry_list_filters_and_search(parking: Cli) -> None:
    seed_entry(parking, entered_at=f"{DAY}T08:00")
    seed_entry(parking, "ENT-02", plate="EV-777", space_kind="ev", entered_at=f"{DAY}T08:20")
    seed_entry(parking, "ENT-03", plate="OLD-01", entered_at="2026-01-09T08:00")
    exit_at(parking, "ENT-03", "2026-01-09T09:00")
    today = parking_ok(parking, "entry-list", "--from-on", DAY, "--to-on", DAY)
    assert [row["code"] for row in today] == ["ENT-01", "ENT-02"]
    assert today[1]["space_kind"] == "ev"
    exited = parking_ok(parking, "entry-list", "--status", "exited")
    assert [row["code"] for row in exited] == ["ENT-03"]
    assert exited[0]["fee_cents"] == 500
    assert exited[0]["duration_minutes"] == 60
    searched = parking_ok(parking, "entry-list", "--search", "EV-7")
    assert [row["plate"] for row in searched] == ["EV-777"]
    lot = parking_ok(parking, "lot-show", "LOT-A")
    assert lot["ev_inside"] == 1
    assert lot["standard_inside"] == 1
    assert lot["accessible_inside"] == 0
    assert lot["free_spaces"] == 8
    assert lot["occupancy_pct_x10"] == 200
