"""Patrol-core deepening: incident timeline and ageing reports."""

from conftest import Cli, flags


def _incident(cli: Cli, code: str, reported: str, severity: str = "serious") -> None:
    cli.ok(
        "incident",
        "report",
        code,
        *flags(
            title=f"Case {code}",
            severity=severity,
            zone="T-01",
            lead="M-01",
            reported_at=reported,
            patient_count="2",
        ),
    )


def test_timeline_summary_exact_offsets_and_quiet_period(zone_member_cli: Cli) -> None:
    _incident(zone_member_cli, "INC-01", "2026-01-10T10:00:00")
    for status, at in [
        ("dispatched", "2026-01-10T10:05:00"),
        ("on_scene", "2026-01-10T10:20:00"),
        ("transporting", "2026-01-10T12:20:00"),
        ("resolved", "2026-01-10T12:50:00"),
    ]:
        zone_member_cli.ok("incident", "advance", "INC-01", status, "--at", at)
    code, payload, _ = zone_member_cli.json("incident", "timeline-summary", "INC-01")
    assert code == 1  # the 120-minute on-scene gap is a quiet period
    assert payload["duration_minutes"] == 170
    assert payload["event_count"] == 5
    assert payload["longest_gap_minutes"] == 120
    assert payload["quiet_periods"] == 1
    assert payload["actors"] == ["dispatch"]
    assert [event["minutes_from_report"] for event in payload["events"]] == [0, 5, 20, 140, 170]
    assert [event["gap_from_previous_minutes"] for event in payload["events"]] == [
        0,
        5,
        15,
        120,
        30,
    ]
    assert payload["events"][0]["at"] == "2026-01-10T10:00:00"
    # A threshold at the gap itself is not quiet: strictly over only.
    relaxed = zone_member_cli.ok(
        "incident", "timeline-summary", "INC-01", "--gap-threshold-minutes", "120"
    )
    assert relaxed["quiet_periods"] == 0
    assert (
        zone_member_cli.validation_error(
            "incident", "timeline-summary", "INC-01", "--gap-threshold-minutes", "0"
        )
        == "out_of_range"
    )
    assert zone_member_cli.error("incident", "timeline-summary", "INC-99") == "incident_not_found"
