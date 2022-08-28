"""Accessibility requests and group visits: holds, ratios, exact cents."""

from __future__ import annotations

from conftest import Cli, flags, seed_member
from guest_support import (
    guest_answer,
    guest_error,
    guest_ok,
    seed_access,
    seed_group,
    seed_guest_base,
)


def test_access_sit_ski_inventory_link_and_overlap(cli: Cli) -> None:
    seed_guest_base(cli)
    request = seed_access(
        cli,
        "AC-10",
        kind="sit_ski",
        equipment="SITSKI-01",
        companions="1",
        needs="Transfer board at the lift",
    )
    assert request["equipment_code"] == "SITSKI-01"
    assert request["equipment_kind"] == "skis"
    assert request["duration_minutes"] == 120
    assert request["guide_code"] is None
    assert request["status"] == "requested"
    guest_error(
        cli,
        "equipment_overlap",
        "access-add",
        "AC-11",
        *flags(
            guest="Cleo",
            kind="sit_ski",
            starts_at="2027-01-10T10:00",
            ends_at="2027-01-10T12:00",
            equipment="SITSKI-01",
        ),
    )
    back_to_back = seed_access(
        cli,
        "AC-12",
        kind="sit_ski",
        equipment="SITSKI-01",
        starts_at="2027-01-10T11:00",
        ends_at="2027-01-10T12:30",
    )
    assert back_to_back["duration_minutes"] == 90
    guest_error(
        cli,
        "equipment_required",
        "access-add",
        "AC-13",
        *flags(
            guest="Cleo",
            kind="adaptive_equipment",
            starts_at="2027-01-10T13:00",
            ends_at="2027-01-10T14:00",
        ),
        exit_code=2,
    )
    guest_error(
        cli,
        "item_not_found",
        "access-add",
        "AC-13",
        *flags(
            guest="Cleo",
            kind="sit_ski",
            starts_at="2027-01-10T13:00",
            ends_at="2027-01-10T14:00",
            equipment="NOPE-01",
        ),
    )
    confirmed = guest_ok(cli, "access-advance", "AC-10", "confirmed")
    assert confirmed["status"] == "confirmed"
    cancelled = guest_ok(cli, "access-advance", "AC-10", "cancelled")
    assert cancelled["status"] == "cancelled"
    # Cancelling frees the inventory for the same window.
    rebooked = seed_access(cli, "AC-14", kind="sit_ski", equipment="SITSKI-01")
    assert rebooked["status"] == "requested"


def test_access_guide_assignment_overlap_and_earned_completion(cli: Cli) -> None:
    seed_guest_base(cli)
    seed_member(cli, "M-02", certs=())
    lesson = seed_access(cli)
    assert lesson["kind"] == "adaptive_lesson"
    guest_error(cli, "guide_required", "access-advance", "AC-01", "confirmed")
    guest_error(cli, "invalid_state_transition", "access-advance", "AC-01", "completed")
    waiting = guest_answer(cli, 1, "access-list", "--unassigned-only")
    assert [row["code"] for row in waiting] == ["AC-01"]
    assigned = guest_ok(cli, "access-assign", "AC-01", *flags(guide="M-01"))
    assert assigned["status"] == "assigned"
    assert assigned["guide_code"] == "M-01"
    assert assigned["guide_name"] == "Member M-01"
    seed_access(cli, "AC-02", starts_at="2027-01-10T10:30", ends_at="2027-01-10T12:00")
    guest_error(cli, "guide_overlap", "access-assign", "AC-02", *flags(guide="M-01"))
    other = guest_ok(cli, "access-assign", "AC-02", *flags(guide="M-02"))
    assert other["guide_code"] == "M-02"
    seed_access(cli, "AC-03", starts_at="2027-01-10T11:00", ends_at="2027-01-10T12:00")
    back_to_back = guest_ok(cli, "access-assign", "AC-03", *flags(guide="M-01"))
    assert back_to_back["status"] == "assigned"
    quiet = guest_answer(cli, 0, "access-list", "--unassigned-only")
    assert quiet == []
    confirmed = guest_ok(cli, "access-advance", "AC-01", "confirmed")
    assert confirmed["status"] == "confirmed"
    guest_error(
        cli,
        "timestamp_out_of_order",
        "access-advance",
        "AC-01",
        "completed",
        *flags(at="2027-01-10T08:00"),
        exit_code=2,
    )
    completed = guest_ok(cli, "access-advance", "AC-01", "completed", *flags(at="2027-01-10T11:05"))
    assert completed["status"] == "completed"
    guest_error(cli, "invalid_access_state", "access-assign", "AC-01", *flags(guide="M-02"))
    by_guide = guest_ok(cli, "access-list", "--guide", "M-01")
    assert [row["code"] for row in by_guide] == ["AC-01", "AC-03"]
    by_day = guest_ok(cli, "access-list", "--from-on", "2027-01-11")
    assert by_day == []


def test_access_window_and_unavailable_inventory_refusals(cli: Cli) -> None:
    seed_guest_base(cli)
    guest_error(
        cli,
        "invalid_duration",
        "access-add",
        "AC-20",
        *flags(
            guest="Ben",
            kind="guided_tour",
            starts_at="2027-01-10T09:00",
            ends_at="2027-01-10T09:10",
        ),
        exit_code=2,
    )
    guest_error(
        cli,
        "invalid_duration",
        "access-add",
        "AC-20",
        *flags(
            guest="Ben",
            kind="guided_tour",
            starts_at="2027-01-10T09:00",
            ends_at="2027-01-10T22:00",
        ),
        exit_code=2,
    )
    cli.ok("school", "item-status", "SITSKI-01", "maintenance")
    guest_error(
        cli,
        "equipment_unavailable",
        "access-add",
        "AC-21",
        *flags(
            guest="Ben",
            kind="sit_ski",
            starts_at="2027-01-10T09:00",
            ends_at="2027-01-10T10:00",
            equipment="SITSKI-01",
        ),
    )
    guest_error(cli, "access_request_not_found", "access-show", "AC-99")
    tour = seed_access(cli, "AC-22", kind="guided_tour")
    guest_error(cli, "member_not_found", "access-assign", "AC-22", *flags(guide="M-99"))
    no_show = guest_ok(cli, "access-advance", "AC-22", "cancelled")
    assert no_show["status"] == "cancelled"
    assert tour["duration_minutes"] == 120


def test_group_chaperone_ratio_exact_and_earned_confirm(cli: Cli) -> None:
    seed_guest_base(cli)
    group = seed_group(cli)
    assert group["headcount"] == 21
    assert group["chaperone_ratio"] == 10
    assert group["required_chaperones"] == 3
    assert group["chaperone_shortfall"] == 1
    assert group["status"] == "booked"
    guest_error(cli, "chaperone_ratio_not_met", "group-advance", "GRP-01", "confirmed")
    updated = guest_ok(cli, "group-update", "GRP-01", *flags(chaperone_count="3"))
    assert updated["chaperone_shortfall"] == 0
    confirmed = guest_ok(cli, "group-advance", "GRP-01", "confirmed")
    assert confirmed["status"] == "confirmed"
    guest_error(cli, "group_locked", "group-update", "GRP-01", *flags(headcount="22"))
    guest_error(
        cli,
        "completion_before_visit",
        "group-advance",
        "GRP-01",
        "completed",
        *flags(on="2027-01-14"),
        exit_code=2,
    )
    completed = guest_ok(cli, "group-advance", "GRP-01", "completed", *flags(on="2027-01-15"))
    assert completed["status"] == "completed"
    corporate = seed_group(cli, "GRP-02", kind="corporate", headcount="26", chaperone_count="1")
    assert corporate["required_chaperones"] == 2
    assert corporate["chaperone_shortfall"] == 1
    club = seed_group(cli, "GRP-03", kind="club", headcount="40", chaperone_count="2")
    assert club["required_chaperones"] == 2
    assert club["chaperone_shortfall"] == 0


def test_group_bundle_pricing_exact_cents_and_discounts(cli: Cli) -> None:
    seed_guest_base(cli)
    small = seed_group(cli, "GRP-10", headcount="21", chaperone_count="3")
    assert small["per_person_cents"] == 2000
    assert small["subtotal_cents"] == 42000
    assert small["discount_pct"] == 0
    assert small["discount_cents"] == 0
    assert small["total_cents"] == 42000
    mid = seed_group(
        cli,
        "GRP-11",
        kind="corporate",
        headcount="25",
        chaperone_count="1",
        lunch_per_person_cents="1010",
        equipment_per_person_cents="0",
    )
    assert mid["subtotal_cents"] == 25250
    assert mid["discount_pct"] == 5
    # 5 percent of 25,250 is 1,262.5, rounded half up to 1,263.
    assert mid["discount_cents"] == 1263
    assert mid["total_cents"] == 23987
    large = seed_group(cli, "GRP-12", headcount="50", chaperone_count="5")
    assert large["subtotal_cents"] == 100000
    assert large["discount_pct"] == 10
    assert large["discount_cents"] == 10000
    assert large["total_cents"] == 90000
    repriced = guest_ok(cli, "group-update", "GRP-10", *flags(headcount="25"))
    assert repriced["required_chaperones"] == 3
    assert repriced["subtotal_cents"] == 50000
    assert repriced["discount_cents"] == 2500
    assert repriced["total_cents"] == 47500
    guest_error(cli, "no_changes", "group-update", "GRP-10", *flags(headcount="25"), exit_code=2)
    guest_error(cli, "invalid_state_transition", "group-advance", "GRP-10", "completed")
    cancelled = guest_ok(cli, "group-advance", "GRP-10", "cancelled")
    assert cancelled["status"] == "cancelled"
    listed = guest_ok(cli, "group-list", "--kind", "corporate", "--from-on", "2027-01-01")
    assert [row["code"] for row in listed] == ["GRP-11"]
    guest_error(cli, "group_not_found", "group-show", "GRP-99")
    guest_error(
        cli,
        "duplicate_group_code",
        "group-add",
        "GRP-11",
        *flags(
            kind="club",
            name="Again",
            contact="Ms Hart",
            visit_on="2027-01-15",
            headcount="10",
        ),
    )
