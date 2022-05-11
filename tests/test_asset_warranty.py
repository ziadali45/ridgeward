"""Asset warranty claims and lifecycle portfolio aggregates."""

from __future__ import annotations

from conftest import Cli, flags
from test_asset_procurement import receive_args, seed_order
from test_asset_recalls import recall_args
from test_asset_register import seed_asset


def claim_args(code: str, **values: str | None) -> tuple[str, ...]:
    return ("asset", "warranty-file", code, *flags(asset="A-01", **values))


def test_warranty_claim_lifecycle(cli: Cli) -> None:
    seed_asset(cli)
    claim = cli.ok(
        *claim_args(
            "WC-01",
            claimed_on="2025-08-01",
            description="Pads fail self-test",
            cost_covered_cents="30000",
        ),
    )
    assert claim["status"] == "filed"
    assert claim["asset_code"] == "A-01"
    skip = cli.error(
        "asset", "warranty-advance", "WC-01", "resolved", "--note", "Fixed", "--on", "2025-08-05"
    )
    assert skip == "invalid_state_transition"
    approved = cli.ok("asset", "warranty-advance", "WC-01", "approved", "--on", "2025-08-03")
    assert approved["status"] == "approved"
    assert approved["resolved_on"] is None
    no_note = cli.error(
        "asset", "warranty-advance", "WC-01", "resolved", "--on", "2025-08-10", exit_code=2
    )
    assert no_note == "missing_field"
    resolved = cli.ok(
        "asset",
        "warranty-advance",
        "WC-01",
        "resolved",
        *flags(note="Pads replaced under warranty", on="2025-08-10"),
    )
    assert resolved["status"] == "resolved"
    assert resolved["resolved_on"] == "2025-08-10"
    assert resolved["resolution_note"] == "Pads replaced under warranty"
    shown = cli.ok("asset", "show", "A-01")
    assert [row["code"] for row in shown["warranty_claims"]] == ["WC-01"]
    terminal = cli.error("asset", "warranty-advance", "WC-01", "approved", "--on", "2025-08-11")
    assert terminal == "invalid_state_transition"


def test_warranty_window_and_coverage_refusals(cli: Cli) -> None:
    seed_asset(cli, warranty_months="12")  # acquired 2025-01-15
    expiry_day = cli.ok(
        *claim_args("WC-01", claimed_on="2026-01-15", description="Last covered day"),
    )
    assert expiry_day["claimed_on"] == "2026-01-15"
    too_late = cli.error(
        *claim_args("WC-02", claimed_on="2026-01-16", description="One day late"),
        exit_code=2,
    )
    assert too_late == "outside_warranty_window"
    too_early = cli.error(
        *claim_args("WC-02", claimed_on="2025-01-14", description="Before purchase"),
        exit_code=2,
    )
    assert too_early == "outside_warranty_window"
    over_cover = cli.error(
        *claim_args(
            "WC-02",
            claimed_on="2025-06-01",
            description="Gold-plated repair",
            cost_covered_cents="120001",
        ),
        exit_code=2,
    )
    assert over_cover == "coverage_exceeds_cost"
    denied = cli.ok(
        *claim_args("WC-02", claimed_on="2025-06-01", description="Cosmetic scratch"),
    )
    assert denied["cost_covered_cents"] == 0
    outcome = cli.ok(
        "asset",
        "warranty-advance",
        "WC-02",
        "denied",
        *flags(note="Cosmetic damage is not covered", on="2025-06-04"),
    )
    assert outcome["status"] == "denied"
    assert outcome["resolved_on"] == "2025-06-04"
    cli.ok("asset", "retire", "A-01", "--reason", "End of life", "--retired-on", "2025-07-01")
    retired_claim = cli.error(
        *claim_args("WC-03", claimed_on="2025-07-02", description="Too late now"),
    )
    assert retired_claim == "asset_not_active"
    assert cli.error("asset", "warranty-advance", "WC-99", "approved") == "warranty_not_found"


def test_portfolio_lifecycle_aggregates(cli: Cli) -> None:
    seed_asset(cli, "A-01", serial_number="CP-100")
    seed_order(cli)
    cli.ok("asset", "order-advance", "PO-01", "sent", "--on", "2025-10-02")
    cli.ok(*receive_args(line="2", quantity="1", received_on="2025-10-20"))
    cli.ok(
        *claim_args(
            "WC-01", claimed_on="2025-08-01", description="Pads", cost_covered_cents="30000"
        )
    )
    cli.ok("asset", "warranty-advance", "WC-01", "approved", "--on", "2025-08-03")
    cli.json(*recall_args(serial_prefix="CP-", severity="critical"))
    code, summary, _ = cli.json("asset", "portfolio", "--as-of", "2025-11-01")
    assert code == 1
    assert summary["open_recalls"] == 1
    assert summary["open_purchase_orders"] == 1
    # Line 1 untouched (360000) plus one radio outstanding (45000).
    assert summary["orders_outstanding_cents"] == 405000
    assert summary["warranty_claims_by_status"] == {"approved": 1}
    assert summary["warranty_covered_cents"] == 30000


def test_warranty_approval_adjusts_covered_cost(cli: Cli) -> None:
    seed_asset(cli)
    cli.ok(
        *claim_args(
            "WC-01", claimed_on="2025-08-01", description="Battery", cost_covered_cents="10000"
        )
    )
    over = cli.error(
        "asset",
        "warranty-advance",
        "WC-01",
        "approved",
        *flags(on="2025-08-03", cost_covered_cents="120001"),
        exit_code=2,
    )
    assert over == "coverage_exceeds_cost"
    approved = cli.ok(
        "asset",
        "warranty-advance",
        "WC-01",
        "approved",
        *flags(on="2025-08-03", cost_covered_cents="25000"),
    )
    assert approved["cost_covered_cents"] == 25000
