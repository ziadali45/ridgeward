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


def test_incident_ageing_buckets_stale_and_leadless(zone_member_cli: Cli) -> None:
    _incident(zone_member_cli, "INC-OLD", "2026-01-08T10:00:00", severity="critical")
    _incident(zone_member_cli, "INC-MID", "2026-01-10T08:00:00", severity="moderate")
    zone_member_cli.ok(
        "incident",
        "report",
        "INC-NEW",
        *flags(title="Fresh", severity="minor", reported_at="2026-01-10T11:30:00"),
    )
    _incident(zone_member_cli, "INC-DONE", "2026-01-09T10:00:00")
    zone_member_cli.ok(
        "incident", "advance", "INC-DONE", "cancelled", "--at", "2026-01-09T11:00:00"
    )
    code, payload, _ = zone_member_cli.json("incident", "ageing", "--as-of", "2026-01-10T12:00:00")
    assert code == 1
    assert payload["open_count"] == 3
    assert payload["stale_count"] == 2
    assert payload["without_lead_count"] == 1
    assert payload["buckets"] == {"under_1h": 1, "1_to_4h": 0, "4_to_24h": 1, "over_24h": 1}
    assert payload["open_by_severity"] == {"critical": 1, "minor": 1, "moderate": 1}
    assert payload["oldest_age_minutes"] == 3000
    ages = [
        (row["incident_code"], row["age_minutes"], row["stale"]) for row in payload["incidents"]
    ]
    assert ages == [("INC-OLD", 3000, True), ("INC-MID", 240, True), ("INC-NEW", 30, False)]
    # Exactly at the threshold is stale; one minute later of slack is not.
    relaxed = zone_member_cli.ok(
        "incident", "ageing", "--as-of", "2026-01-10T12:00:00", "--stale-after-minutes", "3001"
    )
    assert relaxed["stale_count"] == 0
    assert (
        zone_member_cli.validation_error("incident", "ageing", "--as-of", "2026-01-01T00:00:00")
        == "date_before_report"
    )


def test_incident_ageing_empty_board(cli: Cli) -> None:
    payload = cli.ok("incident", "ageing", "--as-of", "2026-01-10T12:00:00")
    assert payload["open_count"] == 0
    assert payload["stale_count"] == 0
    assert payload["without_lead_count"] == 0
    assert payload["buckets"] == {"under_1h": 0, "1_to_4h": 0, "4_to_24h": 0, "over_24h": 0}
    assert payload["open_by_severity"] == {}
    assert payload["oldest_age_minutes"] is None
    assert payload["incidents"] == []
    assert payload["as_of"] == "2026-01-10T12:00:00"
    assert payload["stale_after_minutes"] == 240
    assert payload["buckets"]["over_24h"] == 0
