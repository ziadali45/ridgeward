"""Volunteer onboarding gates and signage inspection lifecycle."""

from __future__ import annotations

from conftest import Cli, flags, seed_member, seed_zone


def test_volunteer_activation_requires_onboarding(cli: Cli) -> None:
    volunteer = cli.ok(
        "volunteer",
        "add",
        "V-01",
        *flags(name="Jamie Helper", email="jamie@example.com", joined_on="2026-01-05"),
    )
    assert isinstance(volunteer, dict) and volunteer["status"] == "applicant"
    assert cli.error("volunteer", "status", "V-01", "active") == "volunteer_onboarding_incomplete"
    assert (
        cli.error(
            "volunteer",
            "hours-log",
            *flags(volunteer="V-01", worked_on="2026-01-10", minutes="240", activity="education"),
        )
        == "volunteer_not_active"
    )
    cli.ok(
        "volunteer",
        "update",
        "V-01",
        *flags(
            orientation_on="2026-01-06", waiver_on="2026-01-06", emergency_contact="Pat 555-0100"
        ),
    )
    active = cli.ok("volunteer", "status", "V-01", "active")
    assert isinstance(active, dict) and active["status"] == "active"


def test_volunteer_hours_bounds_and_recognition(cli: Cli) -> None:
    seed_zone(cli)
    cli.ok(
        "volunteer",
        "add",
        "V-01",
        *flags(
            name="Jamie Helper",
            orientation_on="2026-01-06",
            waiver_on="2026-01-06",
            emergency_contact="Pat 555-0100",
        ),
    )
    cli.ok("volunteer", "status", "V-01", "active")
    entry = cli.ok(
        "volunteer",
        "hours-log",
        *flags(
            volunteer="V-01",
            worked_on="2026-01-10",
            minutes="480",
            activity="patrol_support",
            zone="T-01",
        ),
    )
    assert isinstance(entry, dict) and entry["minutes"] == 480
    assert (
        cli.error(
            "volunteer",
            "hours-log",
            *flags(volunteer="V-01", worked_on="2026-01-10", minutes="600", activity="events"),
            exit_code=2,
        )
        == "volunteer_day_too_long"
    )
    summary = cli.ok("volunteer", "summary")
    assert isinstance(summary, dict)
    assert summary["minutes_by_activity"] == {"patrol_support": 480}
    leader = summary["leaders"][0]
    assert leader["hours"] == 8.0
    assert leader["recognition_tier"] is None


def test_sign_inspection_drives_status_and_due_date(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli)
    cli.ok(
        "safety",
        "campaign-add",
        "CAMP-01",
        *flags(
            name="Slow down",
            theme="speed",
            starts_on="2026-01-01",
            ends_on="2026-03-31",
            status="active",
        ),
    )
    sign = cli.ok(
        "safety",
        "sign-add",
        "SIGN-01",
        *flags(
            zone="T-01",
            kind="warning",
            message="Slow zone ahead",
            campaign="CAMP-01",
            installed_on="2026-01-02",
            interval_days="30",
        ),
    )
    assert isinstance(sign, dict)
    assert sign["next_due_on"] == "2026-02-01"
    code, inspection, _ = cli.json(
        "safety",
        "sign-inspect",
        *flags(sign="SIGN-01", condition="damaged", inspector="M-01", inspected_on="2026-01-20"),
    )
    assert code == 1
    assert isinstance(inspection, dict) and inspection["sign_status"] == "needs_repair"
    assert (
        cli.error(
            "safety",
            "sign-inspect",
            *flags(
                sign="SIGN-01", condition="damaged", action="repaired", inspected_on="2026-01-21"
            ),
            exit_code=2,
        )
        == "inspection_condition_conflict"
    )
    fixed = cli.ok(
        "safety",
        "sign-inspect",
        *flags(
            sign="SIGN-01",
            condition="good",
            action="repaired",
            inspector="M-01",
            inspected_on="2026-01-22",
            interval_days="30",
        ),
    )
    assert isinstance(fixed, dict) and fixed["sign_status"] == "in_place"
    shown = cli.ok("safety", "sign-show", "SIGN-01")
    assert isinstance(shown, dict)
    assert shown["next_due_on"] == "2026-02-21"
    assert len(shown["inspections"]) == 2


def test_campaign_window_and_overdue_signs(cli: Cli) -> None:
    seed_zone(cli)
    assert (
        cli.error(
            "safety",
            "campaign-add",
            "CAMP-01",
            *flags(name="Backwards", theme="helmet", starts_on="2026-03-01", ends_on="2026-01-01"),
            exit_code=2,
        )
        == "campaign_window_invalid"
    )
    cli.ok(
        "safety",
        "sign-add",
        "SIGN-OLD",
        *flags(
            zone="T-01",
            kind="boundary",
            message="Boundary",
            installed_on="2020-01-01",
            interval_days="30",
        ),
    )
    code, overdue, _ = cli.json("safety", "sign-overdue")
    assert code == 1
    assert isinstance(overdue, list) and overdue[0]["code"] == "SIGN-OLD"
    code, summary, _ = cli.json("safety", "summary")
    assert code == 1
    assert isinstance(summary, dict)
    assert summary["overdue_inspections"] == ["SIGN-OLD"]
