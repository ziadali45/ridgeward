"""Event register: drafting, course, officials, opening, cancelling."""

from __future__ import annotations

from conftest import Cli, answer
from event_support import (
    add_event,
    assign_required,
    bad_add,
    enter,
    enter_seniors,
    event_error,
    event_ok,
    official,
    official_error,
    open_event,
)


def test_draft_event_exact_shape_and_filters(event_cli: Cli) -> None:
    race = add_event(event_cli)
    assert race["status"] == "draft"
    assert (race["kind"], race["zone_code"]) == ("race", "T-01")
    assert (race["entry_fee_cents"], race["capacity"]) == (2500, 3)
    assert (race["course_name"], race["course_length_m"], race["course_vertical_m"]) == (
        "North Face GS",
        1200,
        320,
    )
    assert race["course_set"] is True
    assert race["required_officials_met"] is False
    assert race["protest_window_minutes"] == 30
    assert (race["confirmed_entries"], race["spots_remaining"]) == (0, 3)
    assert (race["gross_cents"], race["refunded_cents"], race["net_cents"]) == (0, 0, 0)
    clinic = add_event(
        event_cli,
        "CLINIC-01",
        kind="clinic",
        course_name=None,
        course_length_m=None,
        course_vertical_m=None,
        entry_fee_cents="0",
        starts_at="2026-02-13T09:00:00",
        ends_at="2026-02-13T12:00:00",
    )
    assert clinic["course_set"] is False
    assert clinic["course_length_m"] is None
    assert [row["code"] for row in event_ok(event_cli, "list", "--kind", "race")] == ["RACE-01"]
    assert [row["code"] for row in event_ok(event_cli, "list", "--status", "draft")] == [
        "CLINIC-01",
        "RACE-01",
    ]
    assert [row["code"] for row in event_ok(event_cli, "list", "--search", "clinic")] == [
        "CLINIC-01"
    ]
    shown = event_ok(event_cli, "show", "RACE-01")
    assert shown["officials"] == []


def test_event_shape_refusals(event_cli: Cli) -> None:
    add_event(event_cli)
    bad_add(event_cli, "duplicate_event_code", "RACE-01", name="Again")
    bad_add(
        event_cli,
        "event_ends_before_start",
        "BAD-01",
        2,
        starts_at="2026-02-14T12:00:00",
        ends_at="2026-02-14T09:00:00",
    )
    bad_add(
        event_cli, "event_too_long", "BAD-02", 2, kind="festival", ends_at="2026-02-22T09:00:00"
    )
    bad_add(event_cli, "course_incomplete", "BAD-03", 2, course_name="Nameless length")
    bad_add(event_cli, "zone_not_found", "BAD-04", zone="ZZ-01")
    event_error(event_cli, "event_not_found", "show", "NOPE-01")


def test_opening_requires_course_and_distinct_officials(event_cli: Cli) -> None:
    add_event(event_cli, course_name=None, course_length_m=None, course_vertical_m=None)
    assign_required(event_cli)
    event_error(event_cli, "course_not_set", "status", "RACE-01", "open")
    set_course = event_ok(
        event_cli,
        "course-set",
        "RACE-01",
        "--course-name",
        "Summit Slalom",
        "--course-length-m",
        "900",
    )
    assert set_course["course_set"] is True
    assert set_course["course_vertical_m"] is None
    opened = event_ok(event_cli, "status", "RACE-01", "open")
    assert (opened["previous_status"], opened["status"]) == ("draft", "open")
    assert opened["required_officials_met"] is True
    event_error(
        event_cli,
        "course_locked",
        "course-set",
        "RACE-01",
        "--course-name",
        "Other",
        "--course-length-m",
        "800",
    )


def test_official_assignment_rules(event_cli: Cli) -> None:
    add_event(event_cli)
    event_error(event_cli, "officials_missing", "status", "RACE-01", "open")
    setter = official(event_cli, "official-assign", "M-01", "course_setter")
    assert (setter["member_code"], setter["role"]) == ("M-01", "course_setter")
    official_error(event_cli, "duplicate_official", "official-assign", "M-01", "course_setter")
    official_error(event_cli, "official_role_conflict", "official-assign", "M-01", "safety_lead")
    official(event_cli, "official-assign", "M-02", "safety_lead")
    official(event_cli, "official-assign", "M-03", "timer")
    roles = [
        (row["member_code"], row["role"])
        for row in event_ok(event_cli, "official-list", "--event", "RACE-01")
    ]
    assert roles == [("M-01", "course_setter"), ("M-02", "safety_lead"), ("M-03", "timer")]
    assert official(event_cli, "official-remove", "M-03", "timer")["removed"] is True
    official_error(event_cli, "official_not_found", "official-remove", "M-03", "timer")
    event_ok(event_cli, "status", "RACE-01", "open")
    official_error(event_cli, "required_official_locked", "official-remove", "M-02", "safety_lead")


def test_update_locks_and_capacity_floor(event_cli: Cli) -> None:
    add_event(event_cli)
    corrected = event_ok(
        event_cli, "update", "RACE-01", "--entry-fee-cents", "3000", "--capacity", "2"
    )
    assert (corrected["entry_fee_cents"], corrected["capacity"]) == (3000, 2)
    assign_required(event_cli)
    event_ok(event_cli, "status", "RACE-01", "open")
    event_error(event_cli, "fee_locked", "update", "RACE-01", "--entry-fee-cents", "100")
    enter_seniors(event_cli, 2)
    full = event_ok(event_cli, "show", "RACE-01")
    assert full["status"] == "full"
    event_error(event_cli, "capacity_below_entries", "update", "RACE-01", "--capacity", "1")
    grown = event_ok(event_cli, "update", "RACE-01", "--capacity", "5")
    assert (grown["status"], grown["spots_remaining"]) == ("open", 3)


def test_illegal_transitions_and_empty_start(event_cli: Cli) -> None:
    open_event(event_cli)
    event_error(event_cli, "invalid_state_transition", "status", "RACE-01", "completed")
    event_error(event_cli, "no_entries", "status", "RACE-01", "running")
    add_event(event_cli, "DRAFT-01")
    event_error(event_cli, "invalid_state_transition", "status", "DRAFT-01", "running")


def test_cancel_refunds_every_live_entry_exactly(event_cli: Cli) -> None:
    open_event(event_cli, capacity="2")
    enter_seniors(event_cli, 2)
    waitlisted = enter(event_cli, "ENT-03", "Cid Senior", "1992-05-01", "female")
    assert waitlisted["status"] == "waitlisted"
    withdrawn = event_ok(event_cli, "entry-withdraw", "ENT-02", "--on", "2026-02-10")
    assert withdrawn["promoted_entry"] == "ENT-03"
    cancelled = event_ok(event_cli, "status", "RACE-01", "cancelled", "--reason", "Storm")
    assert cancelled["refunded_count"] == 2
    assert cancelled["refunded_cents_this_move"] == 5000
    assert (cancelled["gross_cents"], cancelled["refunded_cents"], cancelled["net_cents"]) == (
        7500,
        7500,
        0,
    )
    for code in ("ENT-01", "ENT-03"):
        entry = event_ok(event_cli, "entry-show", code)
        assert (entry["status"], entry["fee_refunded_cents"], entry["net_cents"]) == (
            "refunded",
            2500,
            0,
        )
        assert entry["refund_reason"] == "Storm"
    event_error(event_cli, "invalid_state_transition", "status", "RACE-01", "open")
    event_error(event_cli, "event_terminal", "update", "RACE-01", "--name", "Renamed")
    summary = answer(event_cli, 0, "event", "summary", "--as-of", "2026-02-14")
    assert summary["events_by_status"]["cancelled"] == 1
    assert summary["attention"] == 0
