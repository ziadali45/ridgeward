"""Operations analytics: K9, radio, volunteers, aid, evacuation."""

import ops_support as seed
from conftest import Cli


def _dog(cli: Cli, code: str, handler_id: int, status: str = "operational") -> int:
    return seed.k9_dog(
        cli, code, f"Dog {code}", "Malinois", "2021-01-01", "female", status, handler_id
    )


def test_k9_training_consistency_target(cli: Cli) -> None:
    handler = seed.member(cli)
    sharp = _dog(cli, "DOG-01", handler)
    rusty = _dog(cli, "DOG-02", handler)
    for dog, minutes, result, on in [
        (sharp, 240, "pass", "2026-01-20"),
        (sharp, 240, "pass", "2026-01-27"),
        (sharp, 240, "partial", "2026-02-01"),
        (rusty, 120, "pass", "2026-01-10"),
    ]:
        seed.k9_training_session(cli, dog, handler, on, "search", minutes, result)
    report = seed.report(
        cli,
        1,
        "ops",
        "k9-training-consistency",
        "--as-of",
        "2026-02-01",
        "--days",
        "28",
        attention=1,
    )
    assert seed.values(report, "dogs")[0] == [
        0,
        "DOG-01",
        "2026-02-01",
        720,
        False,
        6667,
        3,
        "operational",
        720,
    ]
    assert seed.values(report, "dogs")[1] == [
        22,
        "DOG-02",
        "2026-01-10",
        120,
        True,
        10000,
        1,
        "operational",
        720,
    ]


def test_radio_channel_health_stale(cli: Cli) -> None:
    member_id = seed.member(cli)
    patrol = seed.radio_channel(cli, "CH-01", "Patrol", "155.1", "patrol", "active")
    summit = seed.radio_channel(cli, "CH-02", "Summit", "155.2", "emergency", "active")
    for channel, at, result in [
        (patrol, "2026-02-01T07:00:00", "clear"),
        (patrol, "2026-02-01T08:00:00", "weak"),
        (summit, "2026-01-28T08:00:00", "unreachable"),
    ]:
        seed.radio_check(cli, channel, member_id, at, result, "Base")
    seed.radio_log(
        cli, summit, "2026-01-28T09:00:00", "Base", "Summit", "emergency", "Check summit repeater"
    )
    report = seed.report(
        cli, 1, "ops", "radio-channel-health", "--as-of", "2026-02-01", attention=1
    )
    assert seed.values(report, "channels")[0] == [
        "CH-01",
        2,
        5000,
        0,
        "2026-02-01T08:00:00",
        "weak",
        False,
        "patrol",
        "active",
        0,
        1,
    ]
    assert seed.values(report, "channels")[1] == [
        "CH-02",
        1,
        0,
        1,
        "2026-01-28T08:00:00",
        "unreachable",
        True,
        "emergency",
        "active",
        1,
        0,
    ]


def test_volunteer_retention_quiet(cli: Cli) -> None:
    zone_id = seed.zone(cli)
    steady = seed.volunteer(
        cli, "VOL-01", "Steady", "active", "2024-01-01", "2024-01-05", "2024-01-05"
    )
    drifting = seed.volunteer(
        cli, "VOL-02", "Drifting", "active", "2024-01-01", "2024-01-05", "2024-01-05"
    )
    seed.volunteer(cli, "VOL-03", "New", "active", "2026-01-15", None, "2026-01-16")
    seed.volunteer_hour(cli, steady, zone_id, "2026-01-30", 480, "patrol_support")
    seed.volunteer_hour(cli, drifting, zone_id, "2025-10-01", 240, "events")
    report = seed.report(cli, 1, "ops", "volunteer-retention", "--as-of", "2026-02-01", attention=2)
    assert seed.values(report, "volunteers")[0] == [
        "2026-01-30",
        False,
        True,
        2,
        "active",
        480,
        "VOL-01",
    ]
    assert seed.values(report, "volunteers")[1] == [
        "2025-10-01",
        True,
        True,
        123,
        "active",
        240,
        "VOL-02",
    ]
    assert seed.values(report, "volunteers")[2] == [None, True, False, None, "active", 0, "VOL-03"]
    assert report["median_active_minutes"] == 240


def test_mutual_aid_lead_times_agencies(cli: Cli) -> None:
    seed.incident(cli, "INC-01", "Slide", "high", "on_scene", "2026-01-20T08:00:00")
    cases = [
        ("MA-01", "County SAR", 6, "completed", "2026-01-20T09:00:00", "2026-01-20T11:00:00"),
        ("MA-02", "County SAR", 4, "requested", "2026-01-25T09:00:00", "2026-01-25T12:00:00"),
        ("MA-03", "Air Rescue", 2, "declined", "2026-01-26T09:00:00", "2026-01-26T10:00:00"),
    ]
    for code, agency, count, status, requested, needed in cases:
        seed.mutual_aid_request(cli, code, 1, agency, "personnel", count, status, requested, needed)
    report = seed.report(
        cli, 1, "ops", "mutual-aid-lead-times", "--as-of", "2026-02-01", attention=1
    )
    assert seed.values(report, "agencies")[0] == ["Air Rescue", 6000, 0, 1, 0, 0, 2, 1]
    assert seed.values(report, "agencies")[1] == ["County SAR", 15000, 1, 0, 1, 1, 10, 2]


def test_evacuation_performance_pace(cli: Cli) -> None:
    zone_id = seed.zone(cli, kind="lift")
    lead = seed.member(cli)
    plan = seed.evacuation_plan(cli, "EVP-01", zone_id, "Summit plan", 40, 4, "active")
    done = seed.evacuation_done(
        cli,
        "EVE-01",
        plan,
        lead,
        "completed",
        "2026-01-20T10:00:00",
        "2026-01-20T12:00:00",
        40,
        120,
    )
    for chair in (1, 2):
        seed.evacuation_batch(cli, done, chair, 3, "2026-01-20T10:30:00", "M-01")
    seed.evacuation_open(cli, "EVE-02", plan, lead, "in_progress", "2026-01-30T10:00:00", 5, 10)
    report = seed.report(
        cli,
        1,
        "ops",
        "evacuation-performance",
        "--from-on",
        "2026-01-01",
        "--to-on",
        "2026-02-01",
        attention=1,
    )
    assert seed.values(report, "events")[0] == [
        2,
        160,
        40,
        40,
        120,
        120,
        300,
        "EVE-01",
        300,
        "completed",
    ]
    assert seed.values(report, "events")[1] == [
        0,
        160,
        40,
        5,
        None,
        10,
        200,
        "EVE-02",
        None,
        "in_progress",
    ]
