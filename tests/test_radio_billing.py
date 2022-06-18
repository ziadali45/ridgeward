"""Radio discipline and incident cost recovery in exact cents."""

from __future__ import annotations

from conftest import (
    Cli,
    answer,
    flags,
    seed_member,
    seed_open_incident,
    seed_zone,
    seed_zone_and_member,
)


def seed_incident(cli: Cli, code: str = "INC-01") -> None:
    cli.ok(
        "incident",
        "report",
        code,
        *flags(title="Skier fall", severity="serious", zone="T-01", reported_at="2026-01-10T10:00"),
    )


def test_radio_channel_frequency_and_restricted_traffic(cli: Cli) -> None:
    cli.ok(
        "radio",
        "channel-add",
        "CH-01",
        *flags(name="Patrol main", frequency="146.520", purpose="patrol"),
    )
    assert (
        cli.error("radio", "channel-add", "CH-02", "--name", "Copy", "--frequency", "146.520")
        == "duplicate_frequency"
    )
    assert (
        cli.error(
            "radio",
            "channel-add",
            "CH-02",
            "--name",
            "Bad",
            "--frequency",
            "channel nine",
            exit_code=2,
        )
        == "invalid_frequency"
    )
    cli.ok("radio", "channel-status", "CH-01", "restricted")
    assert (
        cli.error(
            "radio",
            "log-add",
            *flags(channel="CH-01", from_call="Summit", to_call="Base", message="Routine check"),
        )
        == "channel_restricted"
    )
    assert (
        cli.error(
            "radio",
            "log-add",
            *flags(
                channel="CH-01",
                from_call="Summit",
                to_call="Base",
                message="Mayday",
                kind="emergency",
            ),
            exit_code=2,
        )
        == "incident_required"
    )


def test_emergency_traffic_and_radio_checks(cli: Cli) -> None:
    seed_zone_and_member(cli)
    seed_incident(cli)
    cli.ok("radio", "channel-add", "CH-01", "--name", "Patrol main", "--frequency", "146.520")
    code, entry, _ = cli.json(
        "radio",
        "log-add",
        *flags(
            channel="CH-01",
            from_call="Summit",
            to_call="Base",
            message="Toboggan needed",
            kind="emergency",
            incident="INC-01",
            at="2026-01-10T10:05",
        ),
    )
    assert code == 1
    assert isinstance(entry, dict) and entry["incident_code"] == "INC-01"
    entries = cli.ok("radio", "log-list", "--incident", "INC-01")
    assert isinstance(entries, list) and len(entries) == 1
    code, check, _ = cli.json(
        "radio",
        "check-add",
        *flags(
            channel="CH-01",
            member="M-01",
            result="unreachable",
            location="North Ridge",
            at="2026-01-10T10:10",
        ),
    )
    assert code == 1
    assert isinstance(check, dict) and check["result"] == "unreachable"
    code, summary, _ = cli.json("radio", "summary")
    assert code == 1
    assert isinstance(summary, dict)
    assert summary["traffic_by_kind"] == {"emergency": 1}
    assert summary["unreachable_members"][0]["member_code"] == "M-01"


def test_invoice_lifecycle_exact_cents(cli: Cli) -> None:
    seed_zone(cli)
    seed_incident(cli)
    cli.ok(
        "billing",
        "rate-add",
        "RATE-RES",
        *flags(service="rescue", unit="hour", rate_cents="15000", effective_from="2026-01-01"),
    )
    current = cli.ok("billing", "rate-current", "--service", "rescue", "--on", "2026-01-10")
    assert isinstance(current, dict) and current["rate_cents"] == 15000
    invoice = cli.ok(
        "billing",
        "invoice-add",
        "INV-01",
        *flags(payer="Alex Skier", incident="INC-01", payer_email="alex@example.com"),
    )
    assert isinstance(invoice, dict) and invoice["balance_cents"] == 0
    assert cli.error("billing", "invoice-issue", "INV-01", exit_code=2) == "invoice_empty"
    line = cli.ok(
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
    cli.ok(
        "billing",
        "line-add",
        *flags(
            invoice="INV-01",
            service="transport",
            description="Snowmobile transport",
            unit_rate_cents="7500",
        ),
    )
    issued = cli.ok(
        "billing", "invoice-issue", "INV-01", "--issued-on", "2026-01-12", "--due-days", "30"
    )
    assert isinstance(issued, dict)
    assert issued["total_cents"] == 37500
    assert issued["due_on"] == "2026-02-11"
    assert (
        cli.error(
            "billing",
            "line-add",
            *flags(
                invoice="INV-01", service="rescue", description="Late line", unit_rate_cents="100"
            ),
        )
        == "invoice_not_draft"
    )
    assert (
        cli.error(
            "billing",
            "invoice-pay",
            *flags(invoice="INV-01", amount_cents="37501", method="card"),
            exit_code=2,
        )
        == "payment_exceeds_balance"
    )
    payment = cli.ok(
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
    assert cli.error("billing", "invoice-void", "INV-01") == "invalid_state_transition"
    final = cli.ok(
        "billing",
        "invoice-pay",
        *flags(invoice="INV-01", amount_cents="17500", method="card", paid_at="2026-01-25"),
    )
    assert isinstance(final, dict) and final["invoice_status"] == "paid"
    summary = cli.ok("billing", "summary")
    assert isinstance(summary, dict)
    assert summary["billed_cents"] == 37500
    assert summary["collected_cents"] == 37500
    assert summary["outstanding_cents"] == 0


def test_rate_card_mismatch_and_void(cli: Cli) -> None:
    cli.ok(
        "billing",
        "rate-add",
        "RATE-RES",
        *flags(service="rescue", unit="hour", rate_cents="15000", effective_from="2026-01-01"),
    )
    cli.ok("billing", "invoice-add", "INV-02", "--payer", "Sam")
    assert (
        cli.error(
            "billing",
            "line-add",
            *flags(
                invoice="INV-02", service="search", description="Search hours", rate_card="RATE-RES"
            ),
            exit_code=2,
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


def _channel(cli: Cli, code: str = "CH-01", **overrides: str) -> object:
    values = {"name": f"Channel {code}", "frequency": "146.520"}
    values.update(overrides)
    return cli.ok("radio", "channel-add", code, *flags(**values))


def _message(cli: Cli, exit_code: int = 0, **overrides: str) -> object:
    values = {
        "channel": "CH-01",
        "from_call": "Summit",
        "to_call": "Base",
        "message": "All clear on the ridge",
        "at": "2026-01-10T09:00:00",
    }
    values.update(overrides)
    return answer(cli, exit_code, "radio", "log-add", *flags(**values))


def _message_refusal(cli: Cli, exit_code: int = 2, **overrides: str) -> str:
    values = {
        "channel": "CH-01",
        "from_call": "Summit",
        "to_call": "Base",
        "message": "Refused traffic",
        "at": "2026-01-10T09:00:00",
    }
    values.update(overrides)
    return cli.error("radio", "log-add", *flags(**values), exit_code=exit_code)


def test_channel_status_filters_and_no_changes(cli: Cli) -> None:
    _channel(cli, "CH-01")
    _channel(cli, "CH-02", frequency="147.100", purpose="emergency", status="restricted")
    _channel(cli, "CH-03", frequency="148.250", purpose="lift")
    assert cli.error("radio", "channel-status", "CH-01", "active", exit_code=2) == "no_changes"
    restricted = cli.ok("radio", "channel-list", "--status", "restricted")
    assert [row["code"] for row in restricted] == ["CH-02"]
    lift = cli.ok("radio", "channel-list", "--purpose", "lift")
    assert [row["code"] for row in lift] == ["CH-03"]
    assert lift[0]["frequency"] == "148.250"
    patrol_active = cli.ok("radio", "channel-list", "--status", "active", "--purpose", "patrol")
    assert [row["code"] for row in patrol_active] == ["CH-01"]
    retired = cli.ok("radio", "channel-status", "CH-03", "retired")
    assert retired["status"] == "retired"


def test_retired_and_restricted_channel_traffic(cli: Cli) -> None:
    seed_zone(cli)
    seed_open_incident(cli)
    _channel(cli, "CH-01", status="restricted", purpose="emergency")
    _channel(cli, "CH-02", frequency="147.100")
    cli.ok("radio", "channel-status", "CH-02", "retired")
    routine = _message_refusal(cli, exit_code=1, message="Routine check")
    assert routine == "channel_restricted"
    emergency = _message(
        cli, exit_code=1, kind="emergency", incident="INC-01", message="Need a toboggan"
    )
    assert emergency["kind"] == "emergency"
    assert emergency["incident_code"] == "INC-01"
    retired_log = _message_refusal(
        cli, exit_code=1, channel="CH-02", message="Anyone there", at="2026-01-10T09:05:00"
    )
    assert retired_log == "channel_retired"
    seed_member(cli, "M-01", certs=())
    retired_check = cli.error(
        "radio",
        "check-add",
        *flags(channel="CH-02", member="M-01", result="clear", at="2026-01-10T09:10:00"),
    )
    assert retired_check == "channel_retired"


def test_radio_log_validation(cli: Cli) -> None:
    _channel(cli)
    assert _message_refusal(cli, to_call="summit") == "radio_self_call"
    assert _message_refusal(cli, at="2999-01-10T09:00:00") == "date_in_future"
    assert _message_refusal(cli, kind="medical") == "incident_required"
    assert cli.ok("radio", "log-list", "--channel", "CH-01") == []


def test_radio_log_and_check_filters(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01", certs=())
    seed_member(cli, "M-02", certs=())
    seed_open_incident(cli)
    _channel(cli, "CH-01")
    _channel(cli, "CH-02", frequency="147.100", purpose="dispatch")
    _message(cli, message="First routine")
    _message(cli, channel="CH-02", message="Dispatch copy", at="2026-01-10T09:05:00")
    _message(
        cli,
        exit_code=1,
        kind="emergency",
        incident="INC-01",
        message="Need help",
        at="2026-01-10T09:10:00",
    )
    by_channel = cli.ok("radio", "log-list", "--channel", "CH-02")
    assert [row["message"] for row in by_channel] == ["Dispatch copy"]
    by_incident = cli.ok("radio", "log-list", "--incident", "INC-01")
    assert [row["message"] for row in by_incident] == ["Need help"]
    by_kind = cli.ok("radio", "log-list", "--kind", "routine")
    assert [row["message"] for row in by_kind] == ["First routine", "Dispatch copy"]
    limited = cli.ok("radio", "log-list", "--limit", "2")
    assert [row["message"] for row in limited] == ["First routine", "Dispatch copy"]
    cli.ok(
        "radio",
        "check-add",
        *flags(
            channel="CH-01",
            member="M-01",
            result="clear",
            location="Summit",
            at="2026-01-10T08:00:00",
        ),
    )
    cli.ok(
        "radio",
        "check-add",
        *flags(
            channel="CH-01",
            member="M-02",
            result="weak",
            location="Cirque",
            at="2026-01-10T08:30:00",
        ),
    )
    mine = cli.ok("radio", "check-list", "--member", "M-01")
    assert len(mine) == 1
    assert mine[0]["result"] == "clear"
    assert mine[0]["location"] == "Summit"
    weak = cli.ok("radio", "check-list", "--result", "weak")
    assert [row["member_code"] for row in weak] == ["M-02"]
    future_check = cli.error(
        "radio",
        "check-add",
        *flags(channel="CH-01", member="M-01", result="clear", at="2999-01-10T08:00:00"),
        exit_code=2,
    )
    assert future_check == "date_in_future"


def test_radio_summary_stale_and_unreachable(cli: Cli) -> None:
    seed_member(cli, "M-01", certs=())
    seed_member(cli, "M-02", certs=())
    seed_member(cli, "M-03", certs=())
    _channel(cli)
    _message(cli, message="Morning traffic")
    answer(
        cli,
        1,
        "radio",
        "check-add",
        *flags(
            channel="CH-01",
            member="M-02",
            result="unreachable",
            location="North bowl",
            at="2026-01-10T08:00:00",
        ),
    )
    summary = answer(cli, 1, "radio", "summary", "--stale-hours", "12")
    assert summary["traffic_by_kind"] == {"routine": 1}
    # Nobody has a clear check inside the window, so all three are stale.
    assert summary["members_without_clear_check"] == ["M-01", "M-02", "M-03"]
    assert summary["unreachable_members"] == [
        {"member_code": "M-02", "last_unreachable_at": "2026-01-10T08:00:00"}
    ]
