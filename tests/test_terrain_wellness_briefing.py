"""Briefing attention from terrain, debrief, wellness, and error registers."""

from cli_support import BRIEFING_HEADER_KEYS
from conftest import Cli, answer, day_offset, flags
from terrain_debrief_support import (
    export_records,
    morning_briefing,
    resolve_incident,
    seed_hill,
)


def test_exposure_export_and_overdue_debrief_attention(cli: Cli) -> None:
    seed_hill(cli)
    cli.ok(
        "wellness",
        "exposure-add",
        *flags(
            member="M-01",
            zone="T-01",
            kind="patrol",
            started_at=f"{day_offset(0)}T08:00",
            ended_at=f"{day_offset(0)}T12:30",
            altitude_m="2800",
            temperature_c_x10="-85",
        ),
    )
    rows = export_records(cli, "exposure")
    assert len(rows) == 1
    assert rows[0]["member_code"] == "M-01"
    assert rows[0]["minutes"] == 270
    assert rows[0]["temperature_c_x10"] == -85


def test_error_export_and_overdue_debrief_in_briefing(cli: Cli) -> None:
    seed_hill(cli)
    assert cli.error("member", "show", "M-99") == "member_not_found"
    rows = export_records(cli, "errors")
    assert len(rows) == 1
    assert rows[0]["code"] == "member_not_found"
    assert rows[0]["command"] == "member show"
    assert rows[0]["exit_code"] == 1

    resolve_incident(cli, "INC-02", "Lost skier", "moderate")
    cli.ok(
        "debrief",
        "add",
        "DB-02",
        *flags(
            incident="INC-02",
            facilitator="M-02",
            scheduled_at=f"{day_offset(-3)}T09:00",
        ),
    )
    briefing = morning_briefing(cli)
    attention = briefing["attention"]
    assert isinstance(attention, list)
    items = {(entry["area"], entry["item"]) for entry in attention}
    assert ("debrief", "DB-02") in items
    assert briefing["error_events_7d"] == 1


def test_briefing_flags_rostered_member_without_checkin(cli: Cli) -> None:
    seed_hill(cli)
    cli.ok(
        "shift",
        "add",
        "S-01",
        *flags(
            zone="T-01",
            starts_at=f"{day_offset(0)}T08:00",
            ends_at=f"{day_offset(0)}T16:00",
            min_staff="1",
        ),
    )
    cli.ok("shift", "assign", "S-01", "M-01", *flags(role="lead"))
    briefing = morning_briefing(cli)
    attention = briefing["attention"]
    assert isinstance(attention, list)
    missing = [
        entry for entry in attention if entry["area"] == "wellness" and entry["item"] == "M-01"
    ]
    assert len(missing) == 1
    assert "S-01" in str(missing[0]["detail"])
    assert "no check-in" in str(missing[0]["detail"])


def test_briefing_header_shape_and_explicit_date(cli: Cli) -> None:
    seed_hill(cli)
    briefing = answer(cli, 1, "report", "briefing", "--on-date", day_offset(0))
    assert isinstance(briefing, dict)
    assert briefing["on_date"] == day_offset(0)
    header = briefing["header"]
    assert isinstance(header, dict)
    assert set(header) == BRIEFING_HEADER_KEYS
    assert header["active_members"] == 2
    assert header["open_incidents"] == 0
    assert header["wellness_flags_today"] == 1
