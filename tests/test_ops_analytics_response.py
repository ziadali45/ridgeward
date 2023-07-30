"""Operations analytics: K9, radio, volunteers, aid, evacuation."""

import ops_support as seed
from conftest import Cli, answer


def _dog(cli: Cli, code: str, handler_id: int, status: str = "operational") -> int:
    return seed.put(
        cli,
        "k9_dogs",
        code=code,
        name=f"Dog {code}",
        breed="Malinois",
        born_on="2021-01-01",
        sex="female",
        status=status,
        handler_id=handler_id,
    )


def test_k9_training_consistency_target(cli: Cli) -> None:
    handler = seed.member(cli)
    sharp = _dog(cli, "DOG-01", handler)
    rusty = _dog(cli, "DOG-02", handler)
    for index, (dog, minutes, result, on) in enumerate(
        [
            (sharp, 240, "pass", "2026-01-20"),
            (sharp, 240, "pass", "2026-01-27"),
            (sharp, 240, "partial", "2026-02-01"),
            (rusty, 120, "pass", "2026-01-10"),
        ]
    ):
        seed.put(
            cli,
            "k9_training_sessions",
            dog_id=dog,
            handler_id=handler,
            on_date=on,
            kind="search",
            duration_minutes=minutes,
            result=result,
        )
    report = answer(
        cli, 1, "ops", "k9-training-consistency", "--as-of", "2026-02-01", "--days", "28"
    )
    assert isinstance(report, dict)
    assert report["dogs"] == [
        {
            "dog_code": "DOG-01",
            "status": "operational",
            "sessions": 3,
            "minutes": 720,
            "target_minutes": 720,
            "pass_rate_pct_x100": 6667,
            "last_session_on": "2026-02-01",
            "days_since_last": 0,
            "needs_attention": False,
        },
        {
            "dog_code": "DOG-02",
            "status": "operational",
            "sessions": 1,
            "minutes": 120,
            "target_minutes": 720,
            "pass_rate_pct_x100": 10000,
            "last_session_on": "2026-01-10",
            "days_since_last": 22,
            "needs_attention": True,
        },
    ]
    assert report["attention"] == 1


def test_radio_channel_health_stale(cli: Cli) -> None:
    member_id = seed.member(cli)
    patrol = seed.put(
        cli,
        "radio_channels",
        code="CH-01",
        name="Patrol",
        frequency="155.1",
        purpose="patrol",
        status="active",
    )
    summit = seed.put(
        cli,
        "radio_channels",
        code="CH-02",
        name="Summit",
        frequency="155.2",
        purpose="emergency",
        status="active",
    )
    for channel, at, result in [
        (patrol, "2026-02-01T07:00:00", "clear"),
        (patrol, "2026-02-01T08:00:00", "weak"),
        (summit, "2026-01-28T08:00:00", "unreachable"),
    ]:
        seed.put(
            cli,
            "radio_checks",
            channel_id=channel,
            member_id=member_id,
            checked_at=at,
            result=result,
            location="Base",
        )
    seed.put(
        cli,
        "radio_log",
        channel_id=summit,
        logged_at="2026-01-28T09:00:00",
        from_call="Base",
        to_call="Summit",
        kind="emergency",
        message="Check summit repeater",
    )
    report = answer(cli, 1, "ops", "radio-channel-health", "--as-of", "2026-02-01")
    assert isinstance(report, dict)
    assert report["channels"] == [
        {
            "channel_code": "CH-01",
            "purpose": "patrol",
            "status": "active",
            "checks": 2,
            "clear_rate_pct_x100": 5000,
            "weak_checks": 1,
            "unreachable_checks": 0,
            "last_result": "weak",
            "last_checked_at": "2026-02-01T08:00:00",
            "emergency_messages": 0,
            "needs_attention": False,
        },
        {
            "channel_code": "CH-02",
            "purpose": "emergency",
            "status": "active",
            "checks": 1,
            "clear_rate_pct_x100": 0,
            "weak_checks": 0,
            "unreachable_checks": 1,
            "last_result": "unreachable",
            "last_checked_at": "2026-01-28T08:00:00",
            "emergency_messages": 1,
            "needs_attention": True,
        },
    ]
    assert report["attention"] == 1


def test_volunteer_retention_quiet(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    steady = seed.put(
        cli,
        "volunteers",
        code="VOL-01",
        name="Steady",
        status="active",
        joined_on="2024-01-01",
        orientation_on="2024-01-05",
        waiver_on="2024-01-05",
    )
    drifting = seed.put(
        cli,
        "volunteers",
        code="VOL-02",
        name="Drifting",
        status="active",
        joined_on="2024-01-01",
        orientation_on="2024-01-05",
        waiver_on="2024-01-05",
    )
    seed.put(
        cli,
        "volunteers",
        code="VOL-03",
        name="New",
        status="active",
        joined_on="2026-01-15",
        orientation_on=None,
        waiver_on="2026-01-16",
    )
    seed.put(
        cli,
        "volunteer_hours",
        volunteer_id=steady,
        zone_id=zone_id,
        worked_on="2026-01-30",
        minutes=480,
        activity="patrol_support",
    )
    seed.put(
        cli,
        "volunteer_hours",
        volunteer_id=drifting,
        zone_id=zone_id,
        worked_on="2025-10-01",
        minutes=240,
        activity="events",
    )
    report = answer(cli, 1, "ops", "volunteer-retention", "--as-of", "2026-02-01")
    assert isinstance(report, dict)
    assert report["volunteers"] == [
        {
            "volunteer_code": "VOL-01",
            "status": "active",
            "total_minutes": 480,
            "last_worked_on": "2026-01-30",
            "quiet_days": 2,
            "onboarding_complete": True,
            "needs_attention": False,
        },
        {
            "volunteer_code": "VOL-02",
            "status": "active",
            "total_minutes": 240,
            "last_worked_on": "2025-10-01",
            "quiet_days": 123,
            "onboarding_complete": True,
            "needs_attention": True,
        },
        {
            "volunteer_code": "VOL-03",
            "status": "active",
            "total_minutes": 0,
            "last_worked_on": None,
            "quiet_days": None,
            "onboarding_complete": False,
            "needs_attention": True,
        },
    ]
    assert report["median_active_minutes"] == 240
    assert report["attention"] == 2


def test_mutual_aid_lead_times_agencies(cli: Cli) -> None:
    seed.put(
        cli,
        "incidents",
        code="INC-01",
        title="Slide",
        severity="high",
        status="on_scene",
        reported_at="2026-01-20T08:00:00",
    )
    cases = [
        ("MA-01", "County SAR", 6, "completed", "2026-01-20T09:00:00", "2026-01-20T11:00:00"),
        ("MA-02", "County SAR", 4, "requested", "2026-01-25T09:00:00", "2026-01-25T12:00:00"),
        ("MA-03", "Air Rescue", 2, "declined", "2026-01-26T09:00:00", "2026-01-26T10:00:00"),
    ]
    for code, agency, count, status, requested, needed in cases:
        seed.put(
            cli,
            "mutual_aid_requests",
            code=code,
            incident_id=1,
            agency=agency,
            kind="personnel",
            requested_count=count,
            status=status,
            requested_at=requested,
            needed_by=needed,
        )
    report = answer(cli, 1, "ops", "mutual-aid-lead-times", "--as-of", "2026-02-01")
    assert isinstance(report, dict)
    assert report["agencies"] == [
        {
            "agency": "Air Rescue",
            "requests": 1,
            "requested_people": 2,
            "avg_lead_minutes_x100": 6000,
            "completed": 0,
            "declined": 1,
            "open": 0,
            "overdue_open": 0,
        },
        {
            "agency": "County SAR",
            "requests": 2,
            "requested_people": 10,
            "avg_lead_minutes_x100": 15000,
            "completed": 1,
            "declined": 0,
            "open": 1,
            "overdue_open": 1,
        },
    ]
    assert report["attention"] == 1


def test_evacuation_performance_pace(cli: Cli) -> None:
    zone_id = seed.zone(cli, kind="lift")
    lead = seed.member(cli)
    plan = seed.put(
        cli,
        "evacuation_plans",
        code="EVP-01",
        zone_id=zone_id,
        name="Summit plan",
        chair_count=40,
        seats_per_chair=4,
        status="active",
    )
    done = seed.put(
        cli,
        "evacuation_events",
        code="EVE-01",
        plan_id=plan,
        lead_member_id=lead,
        status="completed",
        started_at="2026-01-20T10:00:00",
        completed_at="2026-01-20T12:00:00",
        chairs_cleared=40,
        evacuees_lowered=120,
    )
    for chair in (1, 2):
        seed.put(
            cli,
            "evacuation_batches",
            event_id=done,
            chair_number=chair,
            evacuees=3,
            lowered_at="2026-01-20T10:30:00",
            recorded_by="M-01",
        )
    seed.put(
        cli,
        "evacuation_events",
        code="EVE-02",
        plan_id=plan,
        lead_member_id=lead,
        status="in_progress",
        started_at="2026-01-30T10:00:00",
        chairs_cleared=5,
        evacuees_lowered=10,
    )
    report = answer(
        cli, 1, "ops", "evacuation-performance", "--from-on", "2026-01-01", "--to-on", "2026-02-01"
    )
    assert isinstance(report, dict)
    assert report["events"] == [
        {
            "event_code": "EVE-01",
            "status": "completed",
            "duration_minutes": 120,
            "chairs_cleared": 40,
            "chair_count": 40,
            "evacuees_lowered": 120,
            "batches": 2,
            "minutes_per_chair_x100": 300,
            "evacuees_per_chair_x100": 300,
            "capacity_places": 160,
        },
        {
            "event_code": "EVE-02",
            "status": "in_progress",
            "duration_minutes": None,
            "chairs_cleared": 5,
            "chair_count": 40,
            "evacuees_lowered": 10,
            "batches": 0,
            "minutes_per_chair_x100": None,
            "evacuees_per_chair_x100": 200,
            "capacity_places": 160,
        },
    ]
    assert report["attention"] == 1
