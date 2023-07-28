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
