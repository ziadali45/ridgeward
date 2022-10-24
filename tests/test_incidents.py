"""Incident lifecycle and state-machine rules."""

from __future__ import annotations

import json

from conftest import Cli, flags


def _report(cli: Cli, **extra: str) -> object:
    args = [
        "incident",
        "report",
        "INC-01",
        "--title",
        "Skier fall on North Ridge",
        "--severity",
        "serious",
        "--reported-at",
        "2026-01-10T10:00",
        "--zone",
        "T-01",
        "--mechanism",
        "fall",
        "--patient-count",
        "1",
    ]
    for key, value in extra.items():
        args += [f"--{key.replace('_', '-')}", value]
    return cli.ok(*args)


def test_incident_full_lifecycle(zone_member_cli: Cli) -> None:
    incident = _report(zone_member_cli, lead="M-01")
    assert incident["status"] == "reported"
    assert incident["lead_member_code"] == "M-01"

    for status, at in [
        ("dispatched", "2026-01-10T10:05"),
        ("on_scene", "2026-01-10T10:20"),
        ("transporting", "2026-01-10T10:45"),
        ("resolved", "2026-01-10T11:30"),
    ]:
        moved = zone_member_cli.ok("incident", "advance", "INC-01", status, "--at", at)
        assert moved["status"] == status
    assert moved["resolved_at"] == "2026-01-10T11:30:00"

    shown = zone_member_cli.ok("incident", "show", "INC-01")
    kinds = [event["kind"] for event in shown["timeline"]]
    assert kinds == ["reported", "dispatched", "on_scene", "transporting", "resolved"]


def test_incident_illegal_transitions(zone_cli: Cli) -> None:
    _report(zone_cli)
    code, _, err = zone_cli.json("incident", "advance", "INC-01", "resolved")
    assert code == 1
    payload = json.loads(err)
    assert payload["error"] == "invalid_state_transition"
    assert "dispatched" in payload["message"]

    zone_cli.ok("incident", "advance", "INC-01", "cancelled")
    code, _, err = zone_cli.json("incident", "advance", "INC-01", "dispatched")
    assert code == 1
    assert "terminal" in json.loads(err)["message"]


def test_dispatch_requires_lead(zone_member_cli: Cli) -> None:
    _report(zone_member_cli)
    assert zone_member_cli.error("incident", "advance", "INC-01", "dispatched") == "lead_required"

    zone_member_cli.ok("incident", "lead", "INC-01", "M-01")
    assert (
        zone_member_cli.ok("incident", "advance", "INC-01", "dispatched")["status"] == "dispatched"
    )


def test_incident_validation(zone_cli: Cli) -> None:
    assert (
        zone_cli.error(
            "incident",
            "report",
            "INC-02",
            *flags(title="Future", severity="minor", reported_at="2999-01-01T00:00"),
            exit_code=2,
        )
        == "date_in_future"
    )

    assert (
        zone_cli.error(
            "incident",
            "report",
            "INC-03",
            *flags(title="Negative", severity="minor", patient_count="-1"),
            exit_code=2,
        )
        == "out_of_range"
    )

    _report(zone_cli)
    assert (
        zone_cli.error(
            "incident", "advance", "INC-01", "cancelled", "--at", "2026-01-10T09:00", exit_code=2
        )
        == "date_before_report"
    )


def test_incident_notes_and_list_filters(zone_cli: Cli) -> None:
    _report(zone_cli)
    zone_cli.ok("incident", "note", "INC-01", "Second patroller requested")
    shown = zone_cli.ok("incident", "show", "INC-01")
    assert shown["timeline"][-1]["kind"] == "note"
    assert shown["timeline"][-1]["note"] == "Second patroller requested"

    assert [row["code"] for row in zone_cli.ok("incident", "list", "--severity", "serious")] == [
        "INC-01"
    ]
    assert zone_cli.ok("incident", "list", "--severity", "minor") == []
    assert [row["code"] for row in zone_cli.ok("incident", "list", "--zone", "T-01")] == ["INC-01"]
