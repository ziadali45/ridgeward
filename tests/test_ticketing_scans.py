"""Gate scans and pass status: duplicates, deductions, and expiry."""

from conftest import Cli, flags
from ticketing_support import (
    scan_pass,
    seed_product,
    sell_pass,
    ticket_answer,
    ticket_error,
    ticket_ok,
)


def test_scan_accepted_then_duplicate_flagged(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli, product="MULTI5")
    first = scan_pass(ticket_cli, at="2026-01-10T09:00")
    assert first["result"] == "accepted"
    assert first["reason"] == "ok"
    assert first["duplicate"] is False
    assert first["minutes_since_last"] is None
    assert first["points_deducted"] == 0
    assert first["zone_code"] == "LIFT-01"
    dupe = scan_pass(ticket_cli, 1, at="2026-01-10T09:03")
    assert dupe["result"] == "refused"
    assert dupe["reason"] == "duplicate_scan"
    assert dupe["duplicate"] is True
    assert dupe["minutes_since_last"] == 3
    edge = scan_pass(ticket_cli, 1, at="2026-01-10T09:05")
    assert edge["reason"] == "duplicate_scan"
    assert edge["minutes_since_last"] == 5
    later = scan_pass(ticket_cli, at="2026-01-10T09:06")
    assert later["result"] == "accepted"
    assert later["minutes_since_last"] == 6
    shown = ticket_ok(ticket_cli, "pass-show", "PASS-01")
    assert shown["scans_total"] == 4
    assert shown["accepted_scans"] == 2
    assert shown["refused_scans"] == 2
    assert shown["used_days"] == 1
    assert [scan["reason"] for scan in shown["scans"]] == [
        "ok",
        "duplicate_scan",
        "duplicate_scan",
        "ok",
    ]
    refused = ticket_ok(ticket_cli, "scan-list", "--result", "refused")
    assert [scan["minutes_since_last"] for scan in refused] == [3, 5]
    by_reason = ticket_ok(ticket_cli, "scan-list", "--reason", "duplicate_scan")
    assert len(by_reason) == 2


def test_scan_duplicate_window_can_be_disabled(ticket_cli: Cli) -> None:
    ticket_ok(ticket_cli, "gate-update", "GATE-01", "--duplicate-window-minutes", "0")
    sell_pass(ticket_cli, product="MULTI5")
    scan_pass(ticket_cli, at="2026-01-10T09:00")
    again = scan_pass(ticket_cli, at="2026-01-10T09:01")
    assert again["result"] == "accepted"
    assert again["duplicate"] is False
    assert again["minutes_since_last"] == 1


def test_scan_zone_blackout_and_window_refusals(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli, product="BOWL-DAY")
    wrong = scan_pass(ticket_cli, 1, gate="GATE-01")
    assert (wrong["result"], wrong["reason"]) == ("refused", "wrong_zone")
    right = scan_pass(ticket_cli, gate="GATE-02", at="2026-01-10T09:10")
    assert right["result"] == "accepted"
    sell_pass(ticket_cli, "PASS-02", product="MULTI5")
    early = scan_pass(ticket_cli, 1, pass_code="PASS-02", at="2026-01-09T09:00")
    assert early["reason"] == "not_yet_valid"
    late = scan_pass(ticket_cli, 1, pass_code="PASS-02", at="2026-01-15T09:00")
    assert late["reason"] == "expired"
    ticket_ok(
        ticket_cli,
        "blackout-add",
        *flags(product="MULTI5", blackout_on="2026-01-12", reason="Race day"),
    )
    blacked = scan_pass(ticket_cli, 1, pass_code="PASS-02", at="2026-01-12T09:00")
    assert blacked["reason"] == "blackout"
    ticket_ok(ticket_cli, "blackout-remove", *flags(product="MULTI5", blackout_on="2026-01-12"))
    freed = scan_pass(ticket_cli, pass_code="PASS-02", at="2026-01-12T09:30")
    assert freed["result"] == "accepted"
    ticket_error(
        ticket_cli,
        "pass_not_found",
        "scan",
        "--pass",
        "PASS-99",
        "--gate",
        "GATE-01",
        "--at",
        "2026-01-10T09:00",
    )
    ticket_error(
        ticket_cli,
        "gate_not_found",
        "scan",
        "--pass",
        "PASS-02",
        "--gate",
        "GATE-99",
        "--at",
        "2026-01-10T09:00",
    )


def test_scan_status_and_closed_gate_refusals(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli, product="MULTI5")
    ticket_ok(ticket_cli, "pass-status", "PASS-01", "suspended", "--on", "2026-01-10")
    suspended = scan_pass(ticket_cli, 1)
    assert suspended["reason"] == "suspended"
    ticket_ok(ticket_cli, "pass-status", "PASS-01", "active", "--on", "2026-01-10")
    assert scan_pass(ticket_cli, at="2026-01-10T10:00")["result"] == "accepted"
    ticket_ok(ticket_cli, "pass-status", "PASS-01", "lost", "--on", "2026-01-11")
    lost = scan_pass(ticket_cli, 1, at="2026-01-11T09:00")
    assert lost["reason"] == "lost"
    ticket_ok(ticket_cli, "pass-status", "PASS-01", "active", "--on", "2026-01-11")
    ticket_ok(ticket_cli, "gate-update", "GATE-01", "--status", "closed")
    closed = scan_pass(ticket_cli, 1, at="2026-01-11T10:00")
    assert closed["reason"] == "gate_closed"
    ticket_ok(ticket_cli, "gate-update", "GATE-01", "--status", "open")
    sell_pass(ticket_cli, "PASS-02", product="MULTI5")
    ticket_ok(ticket_cli, "refund", "PASS-02", "--on", "2026-01-06", "--reason", "Changed plans")
    refunded = scan_pass(ticket_cli, 1, pass_code="PASS-02", at="2026-01-11T11:00")
    assert refunded["reason"] == "refunded"


def test_points_scan_deduction_and_exhaustion(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli, product="POINTS20")
    first = scan_pass(ticket_cli, at="2026-01-10T09:00")
    assert first["points_deducted"] == 2
    assert first["points_balance"] == 18
    second = scan_pass(ticket_cli, gate="GATE-02", at="2026-01-10T09:20")
    assert second["points_deducted"] == 3
    assert second["points_balance"] == 15
    shown = ticket_ok(ticket_cli, "pass-show", "PASS-01")
    assert (shown["points_balance"], shown["points_used"]) == (15, 5)
    gate = ticket_ok(ticket_cli, "gate-list", "--zone", "LIFT-01")
    assert gate[0]["points_deducted_total"] == 2
    seed_product(
        ticket_cli, "POINTS4", kind="points", validity_days="30", points="4", price_cents="4000"
    )
    sell_pass(ticket_cli, "PASS-02", product="POINTS4")
    scan_pass(ticket_cli, pass_code="PASS-02", at="2026-01-10T09:00")
    drained = scan_pass(ticket_cli, pass_code="PASS-02", at="2026-01-10T09:10")
    assert drained["points_balance"] == 0
    empty = scan_pass(ticket_cli, 1, pass_code="PASS-02", at="2026-01-10T09:20")
    assert empty["reason"] == "points_exhausted"
    assert empty["points_deducted"] == 0
    assert empty["points_balance"] == 0
    seed_product(
        ticket_cli, "POINTS5", kind="points", validity_days="30", points="5", price_cents="5000"
    )
    sell_pass(ticket_cli, "PASS-03", product="POINTS5")
    scan_pass(ticket_cli, pass_code="PASS-03", at="2026-01-10T09:00")
    scan_pass(ticket_cli, pass_code="PASS-03", at="2026-01-10T09:10")
    # One point left cannot pay a two-point gate.
    short = scan_pass(ticket_cli, 1, pass_code="PASS-03", at="2026-01-10T09:20")
    assert short["reason"] == "points_exhausted"
    assert short["points_balance"] == 1


def test_pass_status_transitions_and_reinstate_window(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli, product="MULTI5")
    ticket_error(
        ticket_cli,
        "invalid_state_transition",
        "pass-status",
        "PASS-01",
        "active",
        "--on",
        "2026-01-10",
    )
    suspended = ticket_ok(ticket_cli, "pass-status", "PASS-01", "suspended", "--on", "2026-01-10")
    assert suspended["status"] == "suspended"
    lost = ticket_ok(ticket_cli, "pass-status", "PASS-01", "lost", "--on", "2026-01-11")
    assert lost["status"] == "lost"
    ticket_error(
        ticket_cli, "pass_expired", "pass-status", "PASS-01", "active", "--on", "2026-01-15"
    )
    found = ticket_ok(ticket_cli, "pass-status", "PASS-01", "active", "--on", "2026-01-14")
    assert found["status"] == "active"
    ticket_error(
        ticket_cli, "pass_not_found", "pass-status", "PASS-99", "lost", "--on", "2026-01-11"
    )


def test_pass_expire_sweep(ticket_cli: Cli) -> None:
    sell_pass(ticket_cli)
    sell_pass(ticket_cli, "PASS-02", product="MULTI5")
    sell_pass(ticket_cli, "PASS-03", product="SEASON")
    ticket_ok(ticket_cli, "pass-status", "PASS-02", "suspended", "--on", "2026-01-10")
    swept = ticket_answer(ticket_cli, 1, "pass-expire", "--as-of", "2026-01-11")
    assert swept["as_of"] == "2026-01-11"
    assert swept["expired_count"] == 1
    assert swept["expired"] == ["PASS-01"]
    assert ticket_ok(ticket_cli, "pass-show", "PASS-01")["status"] == "expired"
    # The suspended multi-day pass keeps its status past its window.
    later = ticket_answer(ticket_cli, 0, "pass-expire", "--as-of", "2026-01-20")
    assert later["expired_count"] == 0
    assert ticket_ok(ticket_cli, "pass-show", "PASS-02")["status"] == "suspended"
    assert ticket_ok(ticket_cli, "pass-show", "PASS-03")["status"] == "active"
    expired_scan = scan_pass(ticket_cli, 1, at="2026-01-20T09:00")
    assert expired_scan["reason"] == "expired"
