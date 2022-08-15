"""Event register: drafting, course, officials, opening, cancelling."""

from __future__ import annotations

from conftest import Cli, answer
from event_support import (
    add_event,
    assign_required,
    enter,
    event_error,
    event_ok,
    open_event,
    seed_event_base,
)


def test_draft_event_exact_shape_and_filters(cli: Cli) -> None:
    seed_event_base(cli)
    race = add_event(cli)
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
        cli,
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
    assert [row["code"] for row in event_ok(cli, "list", "--kind", "race")] == ["RACE-01"]
    assert [row["code"] for row in event_ok(cli, "list", "--status", "draft")] == [
        "CLINIC-01",
        "RACE-01",
    ]
    assert [row["code"] for row in event_ok(cli, "list", "--search", "clinic")] == ["CLINIC-01"]
    shown = event_ok(cli, "show", "RACE-01")
    assert shown["officials"] == []


def test_event_shape_refusals(cli: Cli) -> None:
    seed_event_base(cli)
    add_event(cli)
    event_error(
        cli,
        "duplicate_event_code",
        "add",
        "RACE-01",
        "--name",
        "Again",
        "--kind",
        "race",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-02-14T09:00:00",
        "--ends-at",
        "2026-02-14T12:00:00",
        "--entry-fee-cents",
        "100",
        "--capacity",
        "2",
    )
    event_error(
        cli,
        "event_ends_before_start",
        "add",
        "BAD-01",
        "--name",
        "Backwards",
        "--kind",
        "race",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-02-14T12:00:00",
        "--ends-at",
        "2026-02-14T09:00:00",
        "--entry-fee-cents",
        "100",
        "--capacity",
        "2",
        exit_code=2,
    )
    event_error(
        cli,
        "event_too_long",
        "add",
        "BAD-02",
        "--name",
        "Endless",
        "--kind",
        "festival",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-02-14T09:00:00",
        "--ends-at",
        "2026-02-22T09:00:00",
        "--entry-fee-cents",
        "100",
        "--capacity",
        "2",
        exit_code=2,
    )
    event_error(
        cli,
        "course_incomplete",
        "add",
        "BAD-03",
        "--name",
        "Half course",
        "--kind",
        "race",
        "--zone",
        "T-01",
        "--starts-at",
        "2026-02-14T09:00:00",
        "--ends-at",
        "2026-02-14T12:00:00",
        "--entry-fee-cents",
        "100",
        "--capacity",
        "2",
        "--course-name",
        "Nameless length",
        exit_code=2,
    )
    event_error(cli, "event_not_found", "show", "NOPE-01")
    event_error(
        cli,
        "zone_not_found",
        "add",
        "BAD-04",
        "--name",
        "Nowhere",
        "--kind",
        "race",
        "--zone",
        "ZZ-01",
        "--starts-at",
        "2026-02-14T09:00:00",
        "--ends-at",
        "2026-02-14T12:00:00",
        "--entry-fee-cents",
        "100",
        "--capacity",
        "2",
    )


def test_opening_requires_course_and_distinct_officials(cli: Cli) -> None:
    seed_event_base(cli)
    add_event(cli, course_name=None, course_length_m=None, course_vertical_m=None)
    assign_required(cli)
    event_error(cli, "course_not_set", "status", "RACE-01", "open")
    set_course = event_ok(
        cli,
        "course-set",
        "RACE-01",
        "--course-name",
        "Summit Slalom",
        "--course-length-m",
        "900",
    )
    assert set_course["course_set"] is True
    assert set_course["course_vertical_m"] is None
    opened = event_ok(cli, "status", "RACE-01", "open")
    assert (opened["previous_status"], opened["status"]) == ("draft", "open")
    assert opened["required_officials_met"] is True
    event_error(
        cli,
        "course_locked",
        "course-set",
        "RACE-01",
        "--course-name",
        "Other",
        "--course-length-m",
        "800",
    )


def test_official_assignment_rules(cli: Cli) -> None:
    seed_event_base(cli)
    add_event(cli)
    event_error(cli, "officials_missing", "status", "RACE-01", "open")
    setter = event_ok(
        cli,
        "official-assign",
        "--event",
        "RACE-01",
        "--member",
        "M-01",
        "--role",
        "course_setter",
    )
    assert (setter["member_code"], setter["role"]) == ("M-01", "course_setter")
    event_error(
        cli,
        "duplicate_official",
        "official-assign",
        "--event",
        "RACE-01",
        "--member",
        "M-01",
        "--role",
        "course_setter",
    )
    event_error(
        cli,
        "official_role_conflict",
        "official-assign",
        "--event",
        "RACE-01",
        "--member",
        "M-01",
        "--role",
        "safety_lead",
    )
    event_ok(
        cli,
        "official-assign",
        "--event",
        "RACE-01",
        "--member",
        "M-02",
        "--role",
        "safety_lead",
    )
    event_ok(
        cli,
        "official-assign",
        "--event",
        "RACE-01",
        "--member",
        "M-03",
        "--role",
        "timer",
    )
    roles = [
        (row["member_code"], row["role"])
        for row in event_ok(cli, "official-list", "--event", "RACE-01")
    ]
    assert roles == [("M-01", "course_setter"), ("M-02", "safety_lead"), ("M-03", "timer")]
    removed = event_ok(
        cli,
        "official-remove",
        "--event",
        "RACE-01",
        "--member",
        "M-03",
        "--role",
        "timer",
    )
    assert removed["removed"] is True
    event_error(
        cli,
        "official_not_found",
        "official-remove",
        "--event",
        "RACE-01",
        "--member",
        "M-03",
        "--role",
        "timer",
    )
    event_ok(cli, "status", "RACE-01", "open")
    event_error(
        cli,
        "required_official_locked",
        "official-remove",
        "--event",
        "RACE-01",
        "--member",
        "M-02",
        "--role",
        "safety_lead",
    )


def test_update_locks_and_capacity_floor(cli: Cli) -> None:
    seed_event_base(cli)
    add_event(cli)
    corrected = event_ok(cli, "update", "RACE-01", "--entry-fee-cents", "3000", "--capacity", "2")
    assert (corrected["entry_fee_cents"], corrected["capacity"]) == (3000, 2)
    assign_required(cli)
    event_ok(cli, "status", "RACE-01", "open")
    event_error(cli, "fee_locked", "update", "RACE-01", "--entry-fee-cents", "100")
    enter(cli, "ENT-01", "Ana Senior", "1990-05-01", "female")
    enter(cli, "ENT-02", "Ben Senior", "1988-05-01", "male")
    full = event_ok(cli, "show", "RACE-01")
    assert full["status"] == "full"
    event_error(cli, "capacity_below_entries", "update", "RACE-01", "--capacity", "1")
    grown = event_ok(cli, "update", "RACE-01", "--capacity", "5")
    assert (grown["status"], grown["spots_remaining"]) == ("open", 3)


def test_illegal_transitions_and_empty_start(cli: Cli) -> None:
    seed_event_base(cli)
    open_event(cli)
    event_error(cli, "invalid_state_transition", "status", "RACE-01", "completed")
    event_error(cli, "no_entries", "status", "RACE-01", "running")
    add_event(cli, "DRAFT-01")
    event_error(cli, "invalid_state_transition", "status", "DRAFT-01", "running")


def test_cancel_refunds_every_live_entry_exactly(cli: Cli) -> None:
    seed_event_base(cli)
    open_event(cli, capacity="2")
    enter(cli, "ENT-01", "Ana Senior", "1990-05-01", "female")
    enter(cli, "ENT-02", "Ben Senior", "1988-05-01", "male")
    waitlisted = enter(cli, "ENT-03", "Cid Senior", "1992-05-01", "female")
    assert waitlisted["status"] == "waitlisted"
    withdrawn = event_ok(cli, "entry-withdraw", "ENT-02", "--on", "2026-02-10")
    assert withdrawn["promoted_entry"] == "ENT-03"
    cancelled = event_ok(cli, "status", "RACE-01", "cancelled", "--reason", "Storm")
    assert cancelled["refunded_count"] == 2
    assert cancelled["refunded_cents_this_move"] == 5000
    assert (cancelled["gross_cents"], cancelled["refunded_cents"], cancelled["net_cents"]) == (
        7500,
        7500,
        0,
    )
    for code in ("ENT-01", "ENT-03"):
        entry = event_ok(cli, "entry-show", code)
        assert (entry["status"], entry["fee_refunded_cents"], entry["net_cents"]) == (
            "refunded",
            2500,
            0,
        )
        assert entry["refund_reason"] == "Storm"
    event_error(cli, "invalid_state_transition", "status", "RACE-01", "open")
    event_error(cli, "event_terminal", "update", "RACE-01", "--name", "Renamed")
    summary = answer(cli, 0, "event", "summary", "--as-of", "2026-02-14")
    assert summary["events_by_status"]["cancelled"] == 1
    assert summary["attention"] == 0
