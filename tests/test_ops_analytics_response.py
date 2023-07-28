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
