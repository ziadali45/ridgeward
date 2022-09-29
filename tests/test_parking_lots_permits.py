"""Parking lots and permits: space mix, validity, pro-rata refunds."""

from __future__ import annotations

from conftest import Cli, flags
from parking_support import (
    DAY,
    parking_error,
    parking_ok,
    seed_lot_b,
    seed_permit,
)


def test_lot_space_mix_is_subsets_of_capacity(parking: Cli) -> None:
    lot = parking_ok(parking, "lot-list")[0]
    assert lot["capacity"] == 10
    assert lot["standard_spaces"] == 7
    assert lot["occupancy"] == 0
    assert lot["free_spaces"] == 10
    assert lot["is_full"] is False
    assert lot["occupancy_pct_x10"] == 0
    parking_error(
        parking,
        "spaces_exceed_capacity",
        "lot-add",
        "LOT-X",
        *flags(name="Lot X", zone="BASE-01", capacity="5", ev_spaces="4", accessible_spaces="2"),
        exit_code=2,
    )
    parking_error(
        parking,
        "duplicate_lot_code",
        "lot-add",
        "LOT-A",
        *flags(name="Copy", zone="BASE-01", capacity="5"),
    )
    parking_error(
        parking,
        "zone_not_found",
        "lot-add",
        "LOT-Y",
        *flags(name="Lot Y", zone="NOPE-01", capacity="5"),
    )
    parking_error(
        parking,
        "out_of_range",
        "lot-add",
        "LOT-Z",
        *flags(name="Lot Z", zone="BASE-01", capacity="5", max_stay_minutes="30"),
        exit_code=2,
    )


def test_lot_update_reprices_and_refuses_no_change(parking: Cli) -> None:
    updated = parking_ok(parking, "lot-update", "LOT-A", "--hourly-cents", "600")
    assert updated["hourly_cents"] == 600
    parking_error(
        parking, "no_changes", "lot-update", "LOT-A", "--hourly-cents", "600", exit_code=2
    )
    # The merged mix must fit: 9 EV + 1 accessible in a 10-space lot
    # leaves zero standard spaces, which is allowed; 10 EV is not.
    assert parking_ok(parking, "lot-update", "LOT-A", "--ev-spaces", "9")["standard_spaces"] == 0
    parking_error(
        parking, "spaces_exceed_capacity", "lot-update", "LOT-A", "--ev-spaces", "10", exit_code=2
    )
    shown = parking_ok(parking, "lot-show", "LOT-A")
    assert shown["permits"] == []
    assert shown["entries_inside"] == []
    assert shown["incidents_open"] == []
    parking_error(parking, "lot_not_found", "lot-show", "NOPE-01")


def test_permit_active_only_inside_validity(parking: Cli) -> None:
    permit = seed_permit(parking)
    # Sold 2026-01-01 for 2026-01-10..19: inactive on the sale date.
    assert permit["validity_days"] == 10
    assert permit["is_active"] is False
    assert permit["days_remaining"] == 10
    assert permit["plate"] == "AB123"
    for as_of, active, remaining in (
        ("2026-01-09", False, 10),
        ("2026-01-10", True, 10),
        ("2026-01-15", True, 5),
        ("2026-01-19", True, 1),
        ("2026-01-20", False, 0),
    ):
        rows = parking_ok(parking, "permit-list", "--as-of", as_of)
        assert rows[0]["is_active"] is active, as_of
        assert rows[0]["days_remaining"] == remaining, as_of
    assert parking_ok(parking, "permit-list", "--as-of", "2026-01-09", "--active-only") == []
    active = parking_ok(parking, "permit-list", "--as-of", "2026-01-10", "--active-only")
    assert [row["code"] for row in active] == ["PER-01"]


def test_permit_windows_overlap_and_plate_rules(parking: Cli) -> None:
    seed_permit(parking)
    # Same plate, overlapping window, all-lots coverage: refused.
    parking_error(
        parking,
        "permit_overlap",
        "permit-add",
        "PER-02",
        *flags(
            kind="day",
            plate="ab 123",
            holder="Ana Rey",
            valid_from="2026-01-15",
            valid_until="2026-01-15",
            price_cents="1500",
        ),
    )
    # A day permit spanning two days is not a day permit.
    parking_error(
        parking,
        "invalid_permit_window",
        "permit-add",
        "PER-03",
        *flags(
            kind="day",
            plate="CD456",
            holder="Bo Lind",
            valid_from="2026-01-15",
            valid_until="2026-01-16",
            price_cents="1500",
        ),
        exit_code=2,
    )
    parking_error(
        parking,
        "invalid_plate",
        "permit-add",
        "PER-04",
        *flags(
            kind="day",
            plate="AB*123",
            holder="Bo Lind",
            valid_from="2026-01-15",
            valid_until="2026-01-15",
            price_cents="1500",
        ),
        exit_code=2,
    )
    # Lot-bound permits for one plate at different lots may overlap;
    # an all-lots permit for that plate may not join them.
    seed_lot_b(parking)
    seed_permit(
        parking,
        "PER-05",
        plate="CD456",
        lot="LOT-A",
        valid_from="2026-02-01",
        valid_until="2026-02-28",
        price_cents="8000",
    )
    seed_permit(
        parking,
        "PER-06",
        plate="CD456",
        lot="LOT-B",
        valid_from="2026-02-01",
        valid_until="2026-02-28",
        price_cents="8000",
    )
    parking_error(
        parking,
        "permit_overlap",
        "permit-add",
        "PER-07",
        *flags(
            kind="season",
            plate="CD456",
            holder="Ana Rey",
            valid_from="2026-02-10",
            valid_until="2026-03-10",
            price_cents="8000",
        ),
    )


def test_permit_refund_is_pro_rata_over_remaining_days(parking: Cli) -> None:
    seed_permit(parking)
    parking_error(
        parking,
        "reason_required",
        "permit-refund",
        "PER-01",
        "--refund-on",
        "2026-01-15",
        exit_code=2,
    )
    refunded = parking_ok(
        parking,
        "permit-refund",
        "PER-01",
        "--refund-on",
        "2026-01-15",
        "--reason",
        "Season cut short",
    )
    # 10 days at 10000 cents, refunded on day 6: 4 days return.
    assert refunded["status"] == "refunded"
    assert refunded["refund_cents"] == 4000
    assert refunded["is_active"] is False
    assert refunded["days_remaining"] == 0
    parking_error(
        parking,
        "invalid_state_transition",
        "permit-refund",
        "PER-01",
        "--refund-on",
        "2026-01-16",
        "--reason",
        "Again",
    )
    # Before the window opens every cent returns; after it closes,
    # no validity is left to sell back.
    seed_permit(parking, "PER-08", plate="EF789", price_cents="9999")
    early = parking_ok(
        parking, "permit-refund", "PER-08", "--refund-on", "2026-01-05", "--reason", "Changed mind"
    )
    assert early["refund_cents"] == 9999
    seed_permit(parking, "PER-09", plate="GH012", price_cents="9999")
    parking_error(
        parking,
        "permit_no_refund_value",
        "permit-refund",
        "PER-09",
        "--refund-on",
        "2026-01-20",
        "--reason",
        "Too late",
    )
    # Half-up rounding: 9999 cents, 4 of 10 days left is 3999.6 -> 4000.
    half = parking_ok(
        parking, "permit-refund", "PER-09", "--refund-on", "2026-01-15", "--reason", "Injury"
    )
    assert half["refund_cents"] == 4000


def test_lot_and_permit_list_filters(parking: Cli) -> None:
    seed_lot_b(parking)
    parking_ok(parking, "lot-update", "LOT-B", "--status", "maintenance")
    assert [row["code"] for row in parking_ok(parking, "lot-list", "--status", "open")] == ["LOT-A"]
    assert [row["code"] for row in parking_ok(parking, "lot-list", "--zone", "BASE-01")] == [
        "LOT-A",
        "LOT-B",
    ]
    assert [row["code"] for row in parking_ok(parking, "lot-list", "--search", "lot lot-b")] == [
        "LOT-B"
    ]
    seed_permit(parking)
    seed_permit(
        parking,
        "PER-EMP",
        kind="employee",
        plate="EMP-01",
        holder="Pat Roller",
        valid_from="2026-01-01",
        valid_until="2026-12-31",
        price_cents="0",
        lot="LOT-A",
    )
    employees = parking_ok(parking, "permit-list", "--kind", "employee", "--as-of", DAY)
    assert employees[0]["code"] == "PER-EMP"
    assert employees[0]["price_cents"] == 0
    assert employees[0]["validity_days"] == 365
    assert employees[0]["is_active"] is True
    assert employees[0]["lot_code"] == "LOT-A"
    by_plate = parking_ok(parking, "permit-list", "--plate", "ab123", "--as-of", DAY)
    assert [row["code"] for row in by_plate] == ["PER-01"]
    by_lot = parking_ok(parking, "permit-list", "--lot", "LOT-A", "--as-of", DAY)
    assert [row["code"] for row in by_lot] == ["PER-EMP"]
    shown = parking_ok(parking, "lot-show", "LOT-A")
    assert [row["code"] for row in shown["permits"]] == ["PER-EMP"]
    assert shown["permits_active"] == 1
