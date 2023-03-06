"""Lodge properties, room types, rooms, and rate seasons."""

from __future__ import annotations

from conftest import Cli
from lodge_support import (
    DAY,
    as_dict,
    as_list,
    flag_error,
    lodge_error,
    lodge_ok,
    lodge_validation_error,
    property_refused,
    room_refused,
    room_type_refused,
    season_refused,
    seed_lodge_base,
    seed_property,
    seed_room_type,
    seed_season,
)


def test_property_register_close_reopen_retire(cli: Cli) -> None:
    prop = as_dict(seed_property(cli, name="Alpine Lodge"))
    assert (prop["kind"], prop["status"], prop["rooms"]) == ("lodge", "open", 0)
    property_refused(cli, "duplicate_property_code", "PROP-01")
    lodge_validation_error(
        cli, "reason_required", "property-update", "PROP-01", "--status", "closed"
    )
    closed = as_dict(
        lodge_ok(cli, "property-update", "PROP-01", "--status", "closed", "--reason", "renovation")
    )
    assert (closed["status"], closed["status_reason"]) == ("closed", "renovation")
    lodge_ok(cli, "property-update", "PROP-01", "--status", "maintenance", "--reason", "roof")
    lodge_error(cli, "invalid_state_transition", "property-update", "PROP-01", "--status", "open")
    lodge_ok(cli, "property-update", "PROP-01", "--status", "closed", "--reason", "fixed")
    assert (
        as_dict(lodge_ok(cli, "property-update", "PROP-01", "--status", "open"))["status"] == "open"
    )
    lodge_validation_error(cli, "no_changes", "property-update", "PROP-01", "--status", "open")
    assert [r["code"] for r in as_list(lodge_ok(cli, "property-list", "--kind", "lodge"))] == [
        "PROP-01"
    ]


def test_room_type_register_reprice_and_retire(cli: Cli) -> None:
    seed_property(cli)
    room_type = as_dict(seed_room_type(cli))
    assert (room_type["capacity"], room_type["base_rate_cents"], room_type["bed_kind"]) == (
        2,
        9999,
        "queen",
    )
    room_type_refused(cli, "duplicate_room_type_code", "DBL")
    room_type_refused(cli, "out_of_range", "HUGE", exit_code=2, capacity="13")
    room_type_refused(cli, "property_not_found", "ORPHAN", property="NOPE-01")
    updated = as_dict(
        lodge_ok(cli, "room-type-update", "DBL", "--base-rate-cents", "12000", "--capacity", "3")
    )
    assert (updated["base_rate_cents"], updated["capacity"]) == (12000, 3)
    lodge_validation_error(
        cli, "no_changes", "room-type-update", "DBL", "--base-rate-cents", "12000"
    )
    lodge_validation_error(cli, "reason_required", "room-type-update", "DBL", "--status", "retired")
    retired = as_dict(
        lodge_ok(
            cli, "room-type-update", "DBL", "--status", "retired", "--reason", "converted to suites"
        )
    )
    assert retired["status"] == "retired"
    lodge_error(cli, "invalid_state_transition", "room-type-update", "DBL", "--status", "active")
    assert [r["code"] for r in as_list(lodge_ok(cli, "room-type-list", "--status", "retired"))] == [
        "DBL"
    ]


def test_room_register_features_and_manual_status(cli: Cli) -> None:
    seed_lodge_base(cli)
    room = as_dict(as_list(lodge_ok(cli, "room-list", "--status", "dirty"))[0])
    assert (room["code"], room["floor"], room["status"], room["is_ready"]) == (
        "RM-101",
        1,
        "dirty",
        False,
    )
    assert room["features"] == ["ensuite", "mountain_view"]
    room_refused(cli, "duplicate_room_code", "RM-101")
    room_refused(cli, "invalid_choice", "RM-103", exit_code=2, features="ensuite,sauna")
    seed_property(cli, "PROP-02", kind="hotel")
    room_refused(cli, "room_type_property_mismatch", "RM-201", property="PROP-02")
    # Ready and occupied are earned, never manual targets.
    flag_error(
        cli, "room_ready_earned", "room-update", "RM-101", status="ready", reason="looks clean"
    )
    flag_error(
        cli,
        "room_occupied_earned",
        "room-update",
        "RM-101",
        status="occupied",
        reason="guest arrived",
    )
    lodge_validation_error(
        cli, "reason_required", "room-update", "RM-101", "--status", "maintenance"
    )
    maintained = as_dict(
        lodge_ok(
            cli,
            "room-update",
            "RM-101",
            "--status",
            "maintenance",
            "--reason",
            "shower valve",
            "--floor",
            "2",
        )
    )
    assert (maintained["status"], maintained["floor"]) == ("maintenance", 2)
    lodge_error(
        cli, "room_ready_earned", "room-update", "RM-101", "--status", "ready", "--reason", "fixed"
    )
    back = as_dict(
        lodge_ok(
            cli,
            "room-update",
            "RM-101",
            "--status",
            "dirty",
            "--reason",
            "fixed",
            "--features",
            "ensuite,balcony",
        )
    )
    assert back["features"] == ["ensuite", "balcony"]
    assert [r["code"] for r in as_list(lodge_ok(cli, "room-list", "--floor", "2"))] == ["RM-101"]


def test_season_register_overlap_and_touching(cli: Cli) -> None:
    seed_lodge_base(cli)
    season = as_dict(seed_season(cli))
    # 9,999 at 15,000 bps is 14,998.5, rounded half up.
    assert (season["days"], season["multiplier_bps"], season["example_night_cents"]) == (
        1,
        15000,
        14999,
    )
    season_refused(cli, "season_overlap", "PEAK2", starts_on="2026-01-11", ends_on="2026-01-12")
    season_refused(
        cli, "invalid_interval", "BACK", exit_code=2, starts_on="2026-02-03", ends_on="2026-02-02"
    )
    season_refused(cli, "out_of_range", "WILD", exit_code=2, multiplier_bps="50001")
    touching = as_dict(
        seed_season(
            cli, "SHOULDER", starts_on="2026-01-12", ends_on="2026-01-13", multiplier_bps="8000"
        )
    )
    assert (touching["days"], touching["example_night_cents"]) == (2, 7999)
    listed = as_list(
        lodge_ok(
            cli, "season-list", "--room-type", "DBL", "--from-on", DAY, "--to-on", "2026-01-12"
        )
    )
    assert [row["code"] for row in listed] == ["PEAK", "SHOULDER"]
    assert as_list(lodge_ok(cli, "season-list", "--from-on", "2026-03-01")) == []
