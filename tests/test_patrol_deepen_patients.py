"""Patrol-core deepening: patient outcome and follow-up reports."""

from conftest import Cli, flags, seed_member, seed_zone


def seed_cases(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01")
    cli.ok(
        "incident",
        "report",
        "INC-01",
        *flags(
            title="Collision",
            severity="serious",
            zone="T-01",
            patient_count="3",
            reported_at="2026-01-10T10:00:00",
        ),
    )
    for code, triage in [("PAT-01", "immediate"), ("PAT-02", "delayed"), ("PAT-03", "minimal")]:
        cli.ok("patient", "add", code, *flags(incident="INC-01", triage=triage))
    cli.ok(
        "handover",
        "add",
        "PAT-01",
        *flags(
            destination="hospital",
            receiving_party="County General",
            transport_mode="ambulance",
            handed_over_at="2026-01-10T11:00:00",
        ),
    )
    cli.ok("patient", "status", "PAT-03", "released")
    # A second incident outside the January window must not leak in.
    cli.ok(
        "incident",
        "report",
        "INC-02",
        *flags(
            title="Later", severity="minor", patient_count="1", reported_at="2026-02-01T10:00:00"
        ),
    )
    cli.ok("patient", "add", "PAT-09", *flags(incident="INC-02", triage="immediate"))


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
