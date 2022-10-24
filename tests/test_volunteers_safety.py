"""Volunteer onboarding gates and signage inspection lifecycle."""

from __future__ import annotations

from conftest import Cli, answer, flags, seed_member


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


def test_volunteer_hours_bounds_and_recognition(zone_cli: Cli) -> None:
    zone_cli.ok(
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
    zone_cli.ok("volunteer", "status", "V-01", "active")
    entry = zone_cli.ok(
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
        zone_cli.error(
            "volunteer",
            "hours-log",
            *flags(volunteer="V-01", worked_on="2026-01-10", minutes="600", activity="events"),
            exit_code=2,
        )
        == "volunteer_day_too_long"
    )
    summary = zone_cli.ok("volunteer", "summary")
    assert isinstance(summary, dict)
    assert summary["minutes_by_activity"] == {"patrol_support": 480}
    leader = summary["leaders"][0]
    assert leader["hours"] == 8.0
    assert leader["recognition_tier"] is None


def test_sign_inspection_drives_status_and_due_date(zone_member_cli: Cli) -> None:
    zone_member_cli.ok(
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
    sign = zone_member_cli.ok(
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
    code, inspection, _ = zone_member_cli.json(
        "safety",
        "sign-inspect",
        *flags(sign="SIGN-01", condition="damaged", inspector="M-01", inspected_on="2026-01-20"),
    )
    assert code == 1
    assert isinstance(inspection, dict) and inspection["sign_status"] == "needs_repair"
    assert (
        zone_member_cli.error(
            "safety",
            "sign-inspect",
            *flags(
                sign="SIGN-01", condition="damaged", action="repaired", inspected_on="2026-01-21"
            ),
            exit_code=2,
        )
        == "inspection_condition_conflict"
    )
    fixed = zone_member_cli.ok(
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
    shown = zone_member_cli.ok("safety", "sign-show", "SIGN-01")
    assert isinstance(shown, dict)
    assert shown["next_due_on"] == "2026-02-21"
    assert len(shown["inspections"]) == 2


def test_campaign_window_and_overdue_signs(zone_cli: Cli) -> None:
    assert (
        zone_cli.error(
            "safety",
            "campaign-add",
            "CAMP-01",
            *flags(name="Backwards", theme="helmet", starts_on="2026-03-01", ends_on="2026-01-01"),
            exit_code=2,
        )
        == "campaign_window_invalid"
    )
    zone_cli.ok(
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
    code, overdue, _ = zone_cli.json("safety", "sign-overdue")
    assert code == 1
    assert isinstance(overdue, list) and overdue[0]["code"] == "SIGN-OLD"
    code, summary, _ = zone_cli.json("safety", "summary")
    assert code == 1
    assert isinstance(summary, dict)
    assert summary["overdue_inspections"] == ["SIGN-OLD"]


def _sign(cli: Cli, code: str = "S-01", **overrides: str) -> object:
    values = {
        "zone": "T-01",
        "kind": "warning",
        "message": "Thin ice ahead",
        "installed_on": "2026-01-01",
        "interval_days": "30",
    }
    values.update(overrides)
    return cli.ok("safety", "sign-add", code, *flags(**values))


def _inspect(cli: Cli, sign: str = "S-01", exit_code: int = 0, **overrides: str) -> object:
    values = {"sign": sign, "condition": "good", "inspected_on": "2026-01-15"}
    values.update(overrides)
    return answer(cli, exit_code, "safety", "sign-inspect", *flags(**values))


def test_sign_inspection_status_paths(zone_cli: Cli) -> None:
    seed_member(zone_cli, "M-01", certs=())
    sign = _sign(zone_cli)
    assert sign["next_due_on"] == "2026-01-31"
    missing = _inspect(
        zone_cli, exit_code=1, condition="missing", inspector="M-01", interval_days="45"
    )
    assert missing["sign_status"] == "needs_repair"
    assert missing["inspector_code"] == "M-01"
    assert missing["condition"] == "missing"
    shown = answer(zone_cli, 1, "safety", "sign-show", "S-01")
    assert shown["status"] == "needs_repair"
    assert shown["last_inspected_on"] == "2026-01-15"
    assert shown["next_due_on"] == "2026-03-01"
    conflict = zone_cli.error(
        "safety",
        "sign-inspect",
        *flags(sign="S-01", condition="damaged", action="repaired", inspected_on="2026-01-16"),
        exit_code=2,
    )
    assert conflict == "inspection_condition_conflict"
    repaired = _inspect(zone_cli, condition="good", action="repaired", inspected_on="2026-01-20")
    assert repaired["sign_status"] == "in_place"
    history = zone_cli.ok("safety", "sign-inspections", "--sign", "S-01")
    assert [row["inspected_on"] for row in history] == ["2026-01-20", "2026-01-15"]
    assert history[1]["inspector_code"] == "M-01"
    assert history[0]["inspector_code"] is None


def test_removed_sign_only_accepts_replacement(zone_cli: Cli) -> None:
    _sign(zone_cli)
    removed = _inspect(zone_cli, condition="damaged", action="removed")
    assert removed["sign_status"] == "removed"
    refused = zone_cli.error(
        "safety",
        "sign-inspect",
        *flags(sign="S-01", condition="good", inspected_on="2026-01-16"),
    )
    assert refused == "sign_removed"
    replaced = _inspect(
        zone_cli,
        condition="good",
        action="replaced",
        inspected_on="2026-01-18",
        interval_days="60",
    )
    assert replaced["sign_status"] == "in_place"
    shown = zone_cli.ok("safety", "sign-show", "S-01")
    assert shown["status"] == "in_place"
    assert shown["next_due_on"] == "2026-03-19"
    assert zone_cli.ok("safety", "sign-list", "--status", "removed") == []


def test_sign_overdue_and_summary(zone_cli: Cli) -> None:
    _sign(zone_cli, "S-OLD", installed_on="2020-01-01", interval_days="30")
    _sign(
        zone_cli,
        "S-FAR",
        kind="boundary",
        message="Boundary marker",
        installed_on="2026-01-01",
        interval_days="730",
    )
    _inspect(
        zone_cli,
        "S-FAR",
        exit_code=1,
        condition="faded",
        inspected_on="2026-01-10",
        interval_days="730",
    )
    overdue = answer(zone_cli, 1, "safety", "sign-overdue")
    assert [row["code"] for row in overdue] == ["S-OLD"]
    assert overdue[0]["next_due_on"] == "2020-01-31"
    summary = answer(zone_cli, 1, "safety", "summary")
    assert summary["overdue_inspections"] == ["S-OLD"]
    assert summary["needs_repair"] == ["S-FAR"]
    assert summary["signs_by_status"] == {"in_place": 1, "needs_repair": 1}
    assert summary["campaigns_by_status"] == {}
