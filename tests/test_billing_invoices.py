"""Incident cost recovery: rate cards and invoice lifecycle in exact cents."""

from conftest import Cli, flags
from test_radio_log import seed_incident


def _seed_rescue_rate(cli: Cli) -> None:
    """RATE-RES: rescue at 15000 cents an hour from 2026-01-01."""
    cli.ok(
        "billing",
        "rate-add",
        "RATE-RES",
        *flags(service="rescue", unit="hour", rate_cents="15000", effective_from="2026-01-01"),
    )


def test_invoice_lifecycle_exact_cents(zone_cli: Cli) -> None:
    seed_incident(zone_cli)
    _seed_rescue_rate(zone_cli)
    current = zone_cli.ok("billing", "rate-current", "--service", "rescue", "--on", "2026-01-10")
    assert isinstance(current, dict) and current["rate_cents"] == 15000
    invoice = zone_cli.ok(
        "billing",
        "invoice-add",
        "INV-01",
        *flags(payer="Alex Skier", incident="INC-01", payer_email="alex@example.com"),
    )
    assert isinstance(invoice, dict) and invoice["balance_cents"] == 0
    assert zone_cli.validation_error("billing", "invoice-issue", "INV-01") == "invoice_empty"
    line = zone_cli.ok(
        "billing",
        "line-add",
        *flags(
            invoice="INV-01",
            service="rescue",
            description="Toboggan rescue, two patrollers",
            quantity="2",
            rate_card="RATE-RES",
        ),
    )
    assert isinstance(line, dict) and line["amount_cents"] == 30000
    zone_cli.ok(
        "billing",
        "line-add",
        *flags(
            invoice="INV-01",
            service="transport",
            description="Snowmobile transport",
            unit_rate_cents="7500",
        ),
    )
    issued = zone_cli.ok(
        "billing", "invoice-issue", "INV-01", "--issued-on", "2026-01-12", "--due-days", "30"
    )
    assert isinstance(issued, dict)
    assert issued["total_cents"] == 37500
    assert issued["due_on"] == "2026-02-11"
    assert (
        zone_cli.error(
            "billing",
            "line-add",
            *flags(
                invoice="INV-01", service="rescue", description="Late line", unit_rate_cents="100"
            ),
        )
        == "invoice_not_draft"
    )
    assert (
        zone_cli.validation_error(
            "billing", "invoice-pay", *flags(invoice="INV-01", amount_cents="37501", method="card")
        )
        == "payment_exceeds_balance"
    )
    payment = zone_cli.ok(
        "billing",
        "invoice-pay",
        *flags(
            invoice="INV-01",
            amount_cents="20000",
            method="insurance",
            paid_at="2026-01-20",
            reference="CLM-9",
        ),
    )
    assert isinstance(payment, dict)
    assert payment["invoice_status"] == "partially_paid"
    assert payment["balance_cents"] == 17500
    assert zone_cli.error("billing", "invoice-void", "INV-01") == "invalid_state_transition"
    final = zone_cli.ok(
        "billing",
        "invoice-pay",
        *flags(invoice="INV-01", amount_cents="17500", method="card", paid_at="2026-01-25"),
    )
    assert isinstance(final, dict) and final["invoice_status"] == "paid"
    summary = zone_cli.ok("billing", "summary")
    assert isinstance(summary, dict)
    assert summary["billed_cents"] == 37500
    assert summary["collected_cents"] == 37500
    assert summary["outstanding_cents"] == 0


def test_rate_card_mismatch_and_void(cli: Cli) -> None:
    _seed_rescue_rate(cli)
    cli.ok("billing", "invoice-add", "INV-02", "--payer", "Sam")
    assert (
        cli.validation_error(
            "billing",
            "line-add",
            *flags(
                invoice="INV-02", service="search", description="Search hours", rate_card="RATE-RES"
            ),
        )
        == "rate_card_service_mismatch"
    )
    voided = cli.ok("billing", "invoice-void", "INV-02")
    assert isinstance(voided, dict) and voided["status"] == "void"
    assert (
        cli.error(
            "billing", "invoice-pay", *flags(invoice="INV-02", amount_cents="100", method="cash")
        )
        == "invoice_not_payable"
    )
