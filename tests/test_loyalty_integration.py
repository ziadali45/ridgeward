"""Loyalty integration: audit, actor, metrics, schema."""

from __future__ import annotations

from conftest import Cli
from loyalty_support import as_dict, as_list, earn_points, seed_programme, seed_reward


def test_mutations_audited_with_actor(cli: Cli) -> None:
    seed_programme(cli)
    seed_reward(cli, points_cost="100")
    earn_points(cli, "EARN-01", "100", "2026-01-10")
    cli.ok(
        "loyalty",
        "redeem-add",
        "RED-01",
        "--member",
        "ANA",
        "--reward",
        "DAY-PASS",
        "--redeemed-on",
        "2026-02-01",
    )
    entries = as_list(cli.ok("audit", "list", "--entity", "loyalty_redemption"))
    assert [(e["action"], e["actor"]) for e in entries] == [
        ("allocate", "dispatch"),
        ("create", "dispatch"),
    ]
    assert entries[0]["detail"]["points"] == 100
    assert entries[0]["detail"]["allocations"] == [{"earn": "EARN-01", "points": 100}]
    earn_entries = as_list(cli.ok("audit", "list", "--entity", "loyalty_earn"))
    assert [(e["action"], e["detail"]["code"]) for e in earn_entries] == [("create", "EARN-01")]


def test_mutation_requires_actor_reads_do_not(cli: Cli) -> None:
    seed_programme(cli)
    assert (
        cli.validation_error(
            "loyalty",
            "tier-add",
            "VIP",
            "--name",
            "Vip",
            "--threshold-points",
            "5000",
            "--earn-multiplier-bps",
            "20000",
            actor=None,
        )
        == "actor_required"
    )
    code, payload, _ = cli.json("loyalty", "tier-list", actor=None)
    assert code == 0
    assert len(as_list(payload)) == 3


def test_metrics_and_health_cover_loyalty_tables(cli: Cli) -> None:
    seed_programme(cli)
    seed_reward(cli, points_cost="100")
    earn_points(cli, "EARN-01", "100", "2026-01-10")
    cli.ok(
        "loyalty",
        "redeem-add",
        "RED-01",
        "--member",
        "ANA",
        "--reward",
        "DAY-PASS",
        "--redeemed-on",
        "2026-02-01",
    )
    metrics = as_dict(cli.ok("metrics"))
    counts = as_dict(metrics["table_counts"])
    assert counts["loyalty_tiers"] == 3
    assert counts["loyalty_members"] == 1
    assert counts["loyalty_rewards"] == 1
    assert counts["loyalty_earns"] == 1
    assert counts["loyalty_redemptions"] == 1
    assert counts["loyalty_redemption_allocations"] == 1
    health = as_dict(cli.ok("health"))
    assert health["schema_version"] == 42
    assert health["status"] == "ok"
