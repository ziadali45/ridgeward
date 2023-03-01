"""Banquet bookings: earned confirmation, deposits, cancellation."""

from __future__ import annotations

from banquet_support import (
    DAY,
    as_dict,
    as_list,
    banquet_error,
    banquet_ok,
    banquet_validation_error,
    booking_error,
    cancel_booking,
    confirm_booking,
    open_space,
    ready_booking,
    seed_booking,
    seed_deposit,
    seed_staffing,
)
from conftest import Cli


def test_booking_money_and_deposit_schedule_exact(banquet_cli: Cli) -> None:
    booking = as_dict(seed_booking(banquet_cli))
    # 121 guests at 12,345 = 1,493,745; plus 250,000 rental.
    assert booking["package_cents"] == 1493745
    assert booking["menu_cents"] == 0
    assert booking["total_cents"] == 1743745
    assert booking["balance_cents"] == 1743745
    assert booking["deposit_due_cents"] == 435936
    assert booking["deposit_paid"] is False
    schedule = as_list(booking["deposit_schedule"])
    assert [as_dict(row)["amount_cents"] for row in schedule] == [435936, 871873, 435936]
    assert [as_dict(row)["cumulative_cents"] for row in schedule] == [
        435936,
        1307809,
        1743745,
    ]
    assert [as_dict(row)["due_on"] for row in schedule] == [None, "2026-06-14", "2026-08-29"]
    assert booking["required_staffing"] == {"servers": 9, "bartenders": 3, "chefs": 2}
    shown = as_dict(banquet_ok(banquet_cli, "booking-show", "BK-01"))
    assert shown["payments"] == []
    assert shown["staffing"]["meets_ratio"] is False  # type: ignore[index]


def test_booking_refusals_capacity_minimum_closed_overlap(banquet_cli: Cli) -> None:
    booking_error(banquet_cli, "capacity_exceeded", guests="201")
    booking_error(banquet_cli, "capacity_exceeded", guests="161", layout="cabaret")
    booking_error(banquet_cli, "below_minimum_guests", guests="49")
    booking_error(banquet_cli, "space_not_found", space="NOPE-01")
    booking_error(banquet_cli, "package_not_found", package="NOPE-01")
    booking_error(banquet_cli, "coordinator_not_found", coordinator="NOPE-01")
    open_space(banquet_cli, "BARN-01", kind="barn")
    banquet_ok(banquet_cli, "space-update", "BARN-01", "--status", "closed", "--reason", "winter")
    booking_error(banquet_cli, "space_not_open", space="BARN-01")
    banquet_ok(banquet_cli, "package-update", "PKG-01", "--status", "retired")
    booking_error(banquet_cli, "package_retired")


def test_space_and_coordinator_overlap_exact_boundary(banquet_cli: Cli) -> None:
    seed_booking(banquet_cli)  # HALL-01 + CO-01, 16:00-23:00
    booking_error(
        banquet_cli, "banquet_overlap", starts_at=f"{DAY}T22:59", ends_at="2026-09-13T01:00"
    )
    boundary = as_dict(
        seed_booking(
            banquet_cli,
            "BK-02",
            client="Bo Lind",
            starts_at=f"{DAY}T23:00",
            ends_at="2026-09-13T01:00",
            guests="80",
        )
    )
    assert boundary["starts_at"] == f"{DAY}T23:00:00"
    # Same slot, other space, same coordinator: still refused.
    open_space(banquet_cli, "BARN-01", kind="barn")
    booking_error(
        banquet_cli,
        "banquet_overlap",
        "BK-03",
        space="BARN-01",
        starts_at=f"{DAY}T18:00",
        ends_at=f"{DAY}T20:00",
        coordinator="CO-01",
    )
    # Cancelling frees the hold at once.
    cancel_booking(banquet_cli, "BK-02", "2026-01-01T09:00")
    freed = as_dict(
        seed_booking(
            banquet_cli,
            "BK-04",
            client="Cy Fox",
            starts_at=f"{DAY}T23:00",
            ends_at="2026-09-13T01:00",
            guests="80",
        )
    )
    assert freed["status"] == "enquiry"


def test_confirmation_is_earned(banquet_cli: Cli) -> None:
    seed_booking(banquet_cli, coordinator=None)
    banquet_error(banquet_cli, "coordinator_missing", "booking-status", "BK-01", "confirmed")
    banquet_ok(banquet_cli, "booking-update", "BK-01", "--coordinator", "CO-01")
    banquet_error(banquet_cli, "deposit_shortfall", "booking-status", "BK-01", "confirmed")
    # One cent short of the tranche still refuses.
    seed_deposit(banquet_cli, amount_cents="435935")
    banquet_error(banquet_cli, "deposit_shortfall", "booking-status", "BK-01", "confirmed")
    seed_deposit(banquet_cli, amount_cents="1")
    banquet_error(banquet_cli, "staffing_shortfall", "booking-status", "BK-01", "confirmed")
    seed_staffing(banquet_cli, servers="8")
    banquet_error(banquet_cli, "staffing_shortfall", "booking-status", "BK-01", "confirmed")
    seed_staffing(banquet_cli)
    confirmed = as_dict(confirm_booking(banquet_cli))
    assert confirmed["status"] == "confirmed"
    assert confirmed["paid_cents"] == 435936
    assert confirmed["balance_cents"] == 1307809


def test_confirmation_rechecks_coordinator_and_space(banquet_cli: Cli) -> None:
    ready_booking(banquet_cli)
    banquet_ok(banquet_cli, "coordinator-update", "CO-01", "--status", "leave")
    banquet_error(banquet_cli, "coordinator_not_active", "booking-status", "BK-01", "confirmed")
    banquet_ok(banquet_cli, "coordinator-update", "CO-01", "--status", "active")
    banquet_ok(
        banquet_cli,
        "space-update",
        "HALL-01",
        "--status",
        "maintenance",
        "--reason",
        "roof work",
    )
    banquet_error(banquet_cli, "space_not_open", "booking-status", "BK-01", "confirmed")


def test_deposit_payments_never_exceed_balance(banquet_cli: Cli) -> None:
    seed_booking(banquet_cli)
    payment = as_dict(seed_deposit(banquet_cli))
    assert payment["paid_cents"] == 435936
    assert payment["balance_cents"] == 1307809
    assert payment["deposit_paid"] is True
    banquet_error(
        banquet_cli,
        "payment_exceeds_balance",
        "deposit-add",
        "--booking",
        "BK-01",
        "--amount-cents",
        "1307810",
    )
    final = as_dict(
        seed_deposit(banquet_cli, amount_cents="1307809", kind="final", method="transfer")
    )
    assert final["balance_cents"] == 0
    banquet_error(
        banquet_cli,
        "payment_exceeds_balance",
        "deposit-add",
        "--booking",
        "BK-01",
        "--amount-cents",
        "1",
    )
    shown = as_dict(banquet_ok(banquet_cli, "booking-show", "BK-01"))
    assert len(as_list(shown["payments"])) == 2
    assert shown["payments_count"] == 2


def test_booking_update_rederives_money(banquet_cli: Cli) -> None:
    seed_booking(banquet_cli)
    banquet_ok(
        banquet_cli,
        "menu-add",
        "--booking",
        "BK-01",
        "--course",
        "main",
        "--name",
        "Lamb upgrade",
        "--per-head-cents",
        "1500",
    )
    updated = as_dict(banquet_ok(banquet_cli, "booking-update", "BK-01", "--guests", "100"))
    # 100 x 12,345 = 1,234,500; menu 100 x 1,500 = 150,000.
    assert updated["package_cents"] == 1234500
    assert updated["menu_cents"] == 150000
    assert updated["total_cents"] == 1634500
    assert updated["required_staffing"] == {"servers": 7, "bartenders": 2, "chefs": 2}
    banquet_error(banquet_cli, "below_minimum_guests", "booking-update", "BK-01", "--guests", "49")
    banquet_error(banquet_cli, "capacity_exceeded", "booking-update", "BK-01", "--guests", "201")
    banquet_validation_error(banquet_cli, "no_changes", "booking-update", "BK-01")


def test_cancellation_tiers_exact(banquet_cli: Cli) -> None:
    # Paid in full, cancel 200 days out: 10 percent kept.
    seed_booking(banquet_cli)
    seed_deposit(banquet_cli, amount_cents="1743745", kind="final")
    cancelled = as_dict(cancel_booking(banquet_cli, "BK-01", "2026-02-24T16:00"))
    assert cancelled["days_before"] == 200
    assert cancelled["fee_pct"] == 10
    assert cancelled["cancellation_fee_cents"] == 174375  # 174,374.5 half up
    assert cancelled["refund_cents"] == 1569370
    assert cancelled["balance_cents"] == 0
    banquet_error(
        banquet_cli,
        "booking_cancelled",
        "deposit-add",
        "--booking",
        "BK-01",
        "--amount-cents",
        "1",
    )


def test_cancellation_inside_last_month_amount_due(banquet_cli: Cli) -> None:
    seed_booking(banquet_cli)
    seed_deposit(banquet_cli)  # only the 435,936 tranche paid
    cancelled = as_dict(cancel_booking(banquet_cli, "BK-01", "2026-09-02T16:00"))
    assert cancelled["days_before"] == 10
    assert cancelled["fee_pct"] == 75
    assert cancelled["cancellation_fee_cents"] == 1307809  # 1,307,808.75 half up
    assert cancelled["refund_cents"] == 0
    assert cancelled["amount_due_cents"] == 871873
    assert cancelled["balance_cents"] == 871873
    banquet_validation_error(banquet_cli, "reason_required", "booking-status", "BK-01", "cancelled")


def test_complete_only_from_confirmed_after_start(banquet_cli: Cli) -> None:
    ready_booking(banquet_cli)
    banquet_error(
        banquet_cli,
        "invalid_state_transition",
        "booking-status",
        "BK-01",
        "completed",
        "--at",
        f"{DAY}T23:30",
    )
    confirm_booking(banquet_cli)
    banquet_error(
        banquet_cli,
        "event_not_started",
        "booking-status",
        "BK-01",
        "completed",
        "--at",
        f"{DAY}T15:59",
    )
    completed = as_dict(
        banquet_ok(banquet_cli, "booking-status", "BK-01", "completed", "--at", f"{DAY}T23:30")
    )
    assert completed["status"] == "completed"
    assert completed["settled_at"] == f"{DAY}T23:30:00"
    banquet_error(
        banquet_cli,
        "invalid_state_transition",
        "booking-status",
        "BK-01",
        "cancelled",
        "--reason",
        "too late",
    )
