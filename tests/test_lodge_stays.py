"""Lodge housekeeping, check-in/out, and folio settlement."""

from __future__ import annotations

import pytest

from conftest import Cli
from lodge_support import (
    DAY,
    as_dict,
    as_list,
    check_in,
    confirm,
    lodge_answer,
    lodge_error,
    lodge_ok,
    lodge_validation_error,
    ready_room,
    seed_lodge_base,
    seed_reservation,
    seed_room,
    seed_room_type,
    seed_task,
    task_refused,
)


def test_housekeeping_inspection_earns_ready(cli: Cli) -> None:
    seed_lodge_base(cli)
    task = as_dict(seed_task(cli, assigned="Mia Chen"))
    assert (task["status"], task["room_status"], task["estimated_minutes"]) == (
        "pending",
        "dirty",
        45,
    )
    task_refused(cli, "housekeeping_task_open", "HK-02")
    task_refused(cli, "room_not_occupied", "HK-03", room="RM-102", kind="stayover")
    lodge_error(cli, "invalid_state_transition", "housekeeping-status", "HK-01", "cleaned")
    lodge_ok(cli, "housekeeping-status", "HK-01", "in_progress", "--at", f"{DAY}T08:00")
    cleaned = as_dict(
        lodge_ok(
            cli,
            "housekeeping-status",
            "HK-01",
            "cleaned",
            "--at",
            f"{DAY}T08:35",
            "--actual-minutes",
            "35",
        )
    )
    assert (cleaned["status"], cleaned["room_status"], cleaned["actual_minutes"]) == (
        "cleaned",
        "dirty",
        35,
    )
    lodge_validation_error(cli, "reason_required", "housekeeping-status", "HK-01", "pending")
    failed = as_dict(
        lodge_ok(
            cli, "housekeeping-status", "HK-01", "pending", "--reason", "bathroom mirror streaked"
        )
    )
    assert (
        failed["status"],
        failed["inspection_attempts"],
        failed["room_ready"],
        failed["inspection_failed"],
    ) == ("pending", 1, False, True)
    lodge_ok(cli, "housekeeping-status", "HK-01", "in_progress", "--at", f"{DAY}T09:00")
    lodge_ok(
        cli,
        "housekeeping-status",
        "HK-01",
        "cleaned",
        "--at",
        f"{DAY}T09:20",
        "--actual-minutes",
        "20",
    )
    passed = as_dict(
        lodge_ok(cli, "housekeeping-status", "HK-01", "inspected", "--at", f"{DAY}T09:25")
    )
    assert (
        passed["status"],
        passed["inspection_attempts"],
        passed["room_status"],
        passed["room_ready"],
    ) == ("inspected", 2, "ready", True)
    seed_task(cli, "HK-09", room="RM-102")
    overdue = as_list(lodge_answer(cli, 1, "housekeeping-list", "--overdue-only", "--as-of", DAY))
    assert [(row["code"], row["overdue_days"]) for row in overdue] == [("HK-09", 1)]


def test_checkin_early_fee_overlap_and_assignment(cli: Cli) -> None:
    seed_lodge_base(cli)
    seed_reservation(cli)
    ready_room(cli)
    lodge_error(
        cli,
        "reservation_not_confirmed",
        "reservation-checkin",
        "RES-01",
        "--room",
        "RM-101",
        "--at",
        f"{DAY}T15:00",
    )
    confirm(cli)
    lodge_error(
        cli,
        "room_not_ready",
        "reservation-checkin",
        "RES-01",
        "--room",
        "RM-102",
        "--at",
        f"{DAY}T15:00",
    )
    seed_room_type(
        cli, "SGL", name="Single", capacity="1", base_rate_cents="5000", bed_kind="single"
    )
    seed_room(cli, "RM-201", room_type="SGL", floor="2", features="ensuite")
    lodge_error(
        cli,
        "room_assignment_mismatch",
        "reservation-checkin",
        "RES-01",
        "--room",
        "RM-201",
        "--at",
        f"{DAY}T15:00",
    )
    lodge_error(
        cli,
        "checkin_before_stay",
        "reservation-checkin",
        "RES-01",
        "--room",
        "RM-101",
        "--at",
        "2026-01-09T15:00",
    )
    # 08:00 arrival is the 50 percent early tier on 9,999.
    arrived = as_dict(check_in(cli, at=f"{DAY}T08:00"))
    assert (arrived["status"], arrived["room_code"], arrived["early_fee_cents"]) == (
        "checked_in",
        "RM-101",
        5000,
    )
    assert (arrived["charges_cents"], arrived["folio_total_cents"], arrived["balance_cents"]) == (
        5000,
        24998,
        19998,
    )
    seed_reservation(cli, "RES-02", guest="Ben Ito")
    confirm(cli, "RES-02")
    lodge_error(
        cli,
        "room_overlap",
        "reservation-checkin",
        "RES-02",
        "--room",
        "RM-101",
        "--at",
        f"{DAY}T16:00",
    )
    room = as_dict(as_list(lodge_ok(cli, "room-list", "--status", "occupied"))[0])
    assert (room["code"], room["current_reservation"]) == ("RM-101", "RES-01")


def test_folio_charges_late_checkout_and_earned_settled(cli: Cli) -> None:
    seed_lodge_base(cli)
    seed_reservation(cli)
    confirm(cli)
    ready_room(cli)
    check_in(cli)  # 15:00, no early fee
    charge = as_dict(
        lodge_ok(
            cli,
            "charge-add",
            "--reservation",
            "RES-01",
            "--kind",
            "minibar",
            "--description",
            "Minibar",
            "--quantity",
            "2",
            "--unit-cents",
            "1500",
        )
    )
    assert (charge["total_cents"], charge["charges_cents"], charge["folio_total_cents"]) == (
        3000,
        3000,
        22998,
    )
    # Early/late kinds are not manual choices at all (exit 2).
    with pytest.raises(SystemExit) as excinfo:
        cli.json(
            "lodge",
            "charge-add",
            "--reservation",
            "RES-01",
            "--kind",
            "early_checkin",
            "--description",
            "Sneaky",
            "--unit-cents",
            "100",
        )
    assert excinfo.value.code == 2
    payment = as_dict(
        lodge_ok(
            cli,
            "payment-add",
            "--reservation",
            "RES-01",
            "--method",
            "card",
            "--amount-cents",
            "10000",
        )
    )
    assert (payment["purpose"], payment["paid_cents"], payment["balance_cents"]) == (
        "folio",
        15000,
        7998,
    )
    # 13:00 departure is 120 late minutes: 25 percent of 9,999.
    left = as_dict(lodge_ok(cli, "reservation-checkout", "RES-01", "--at", "2026-01-12T13:00"))
    assert (left["status"], left["late_fee_cents"], left["room_status"], left["turnover_task"]) == (
        "checked_out",
        2500,
        "dirty",
        "HK-RES-01",
    )
    assert (
        left["charges_cents"],
        left["folio_total_cents"],
        left["balance_cents"],
        left["folio_status"],
    ) == (5500, 25498, 10498, "open")
    lodge_error(
        cli,
        "reservation_not_chargeable",
        "charge-add",
        "--reservation",
        "RES-01",
        "--kind",
        "parking",
        "--description",
        "Parking",
        "--unit-cents",
        "1000",
    )
    settled = as_dict(
        lodge_ok(
            cli,
            "payment-add",
            "--reservation",
            "RES-01",
            "--method",
            "cash",
            "--amount-cents",
            "10498",
        )
    )
    assert (settled["balance_cents"], settled["refund_due_cents"], settled["folio_status"]) == (
        0,
        0,
        "settled",
    )
    shown = as_dict(lodge_ok(cli, "reservation-show", "RES-01"))
    assert [c["kind"] for c in shown["charges"]] == ["minibar", "late_checkout"]
    tasks = as_list(lodge_ok(cli, "housekeeping-list", "--room", "RM-101", "--status", "pending"))
    assert [(t["code"], t["kind"], t["priority"]) for t in tasks] == [
        ("HK-RES-01", "turnover", "high")
    ]
