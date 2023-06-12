"""Patrol-core deepening: patient outcome and follow-up reports."""

from conftest import Cli, flags, seed_member, seed_zone


def seed_cases(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01")
    cases = [
        ("INC-01", "serious", "3", "2026-01-10T10:00:00"),
        ("INC-02", "minor", "1", "2026-02-01T10:00:00"),
    ]
    for code, severity, count, at in cases:
        cli.ok(
            "incident",
            "report",
            code,
            "--title",
            f"Case {code}",
            "--severity",
            severity,
            "--zone",
            "T-01",
            "--patient-count",
            count,
            "--reported-at",
            at,
        )
    for code, triage in [("PAT-01", "immediate"), ("PAT-02", "delayed"), ("PAT-03", "minimal")]:
        cli.ok("patient", "add", code, "--incident", "INC-01", "--triage", triage)
    cli.ok(
        "handover",
        "add",
        "PAT-01",
        "--destination",
        "hospital",
        "--receiving-party",
        "County General",
        "--transport-mode",
        "ambulance",
        "--handed-over-at",
        "2026-01-10T11:00:00",
    )
    cli.ok("patient", "status", "PAT-03", "released")
    cli.ok("patient", "add", "PAT-09", "--incident", "INC-02", "--triage", "immediate")


def test_patient_outcomes_matrix_and_window(cli: Cli) -> None:
    seed_cases(cli)
    payload = cli.ok(
        "patient", "outcomes", "--from", "2026-01-01T00:00:00", "--to", "2026-02-01T00:00:00"
    )
    assert payload["patients"] == 3
    assert payload["by_triage_status"]["immediate"] == {
        "under_care": 0,
        "transported": 0,
        "handed_over": 1,
        "released": 0,
        "deceased": 0,
    }
    assert payload["by_triage_status"]["expectant"]["under_care"] == 0
    assert payload["by_status"] == {
        "under_care": 1,
        "transported": 0,
        "handed_over": 1,
        "released": 1,
        "deceased": 0,
    }
    assert payload["still_open"] == 1
    assert payload["closed"] == 2
    assert payload["closed_pct_x100"] == 6667
    assert payload["handed_over_pct_x100"] == 3333
    assert payload["handover_destinations"]["hospital"] == 1
    assert payload["handover_destinations"]["family"] == 0
    assert payload["transport_modes"]["ambulance"] == 1
    # Half-open: the February incident enters only from its own moment.
    february = cli.ok("patient", "outcomes", "--from", "2026-02-01T10:00:00")
    assert february["patients"] == 1
    assert (
        cli.validation_error(
            "patient", "outcomes", "--from", "2026-02-01T00:00:00", "--to", "2026-02-01T00:00:00"
        )
        == "invalid_window"
    )


def test_patient_followups_stale_and_never_assessed(cli: Cli) -> None:
    seed_cases(cli)
    # PAT-02 (delayed, still under care) was assessed at 10:30 and
    # treated at 11:00; PAT-09 was never assessed at all.
    cli.ok(
        "assessment",
        "add",
        "PAT-02",
        *flags(assessed_at="2026-01-10T10:30:00", assessor="M-01", pulse="80"),
    )
    cli.ok(
        "treatment",
        "add",
        "PAT-02",
        *flags(kind="splint", treated_at="2026-01-10T11:00:00", provider="M-01"),
    )
    code, payload, _ = cli.json("patient", "follow-ups", "--as-of", "2026-01-10T13:00:00")
    assert code == 1
    assert payload["open_patients"] == 1  # PAT-09 not yet reported
    assert payload["stale_count"] == 1
    assert payload["never_assessed_count"] == 0
    rows = {row["patient_code"]: row for row in payload["patients"]}
    assert rows["PAT-02"]["last_contact_at"] == "2026-01-10T11:00:00"
    assert rows["PAT-02"]["minutes_since_contact"] == 120
    assert rows["PAT-02"]["stale"] is True
    assert rows["PAT-02"]["never_assessed"] is False
    # One minute earlier PAT-02 is at 119 minutes: not yet stale.
    earlier = cli.ok("patient", "follow-ups", "--as-of", "2026-01-10T12:59:00")
    assert earlier["patients"][0]["minutes_since_contact"] == 119
    assert earlier["stale_count"] == 0
    code, later, _ = cli.json(
        "patient",
        "follow-ups",
        "--as-of",
        "2026-02-01T11:00:00",
        "--stale-after-minutes",
        "10080",
    )
    assert code == 1  # PAT-02 is weeks quiet by February
    quiet = {row["patient_code"]: row for row in later["patients"]}
    assert quiet["PAT-09"]["never_assessed"] is True
    assert quiet["PAT-09"]["minutes_since_contact"] == 60
    assert quiet["PAT-09"]["last_contact_at"] == "2026-02-01T10:00:00"


def test_patient_reports_empty(cli: Cli) -> None:
    outcomes = cli.ok("patient", "outcomes")
    assert outcomes["patients"] == 0
    assert outcomes["closed_pct_x100"] == 0
    assert outcomes["handed_over_pct_x100"] == 0
    assert outcomes["still_open"] == 0
    assert outcomes["by_triage_status"]["immediate"]["under_care"] == 0
    followups = cli.ok("patient", "follow-ups", "--as-of", "2026-01-10T12:00:00")
    assert followups["open_patients"] == 0
    assert followups["stale_count"] == 0
    assert followups["never_assessed_count"] == 0
    assert followups["patients"] == []
    assert outcomes["from_at"] is None
    assert outcomes["to_at"] is None
    assert outcomes["closed"] == 0
    assert followups["stale_after_minutes"] == 120
    assert outcomes["by_status"]["deceased"] == 0
