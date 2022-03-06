"""Patient care: triage, vitals validation, treatments, handovers."""

from __future__ import annotations

from conftest import Cli, seed_member, seed_zone


def seed_patient(cli: Cli, *, patient_count: int = 2) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01")
    cli.ok(
        "incident",
        "report",
        "INC-01",
        "--title",
        "Collision",
        "--severity",
        "serious",
        "--zone",
        "T-01",
        "--patient-count",
        str(patient_count),
        "--reported-at",
        "2026-12-23T06:00:00",
    )
    cli.ok(
        "patient",
        "add",
        "PAT-01",
        "--incident",
        "INC-01",
        "--triage",
        "immediate",
        "--age-band",
        "adult",
        "--complaint",
        "leg injury",
        "--allergies",
        "penicillin",
    )


def test_patient_count_cannot_exceed_incident_declaration(cli: Cli) -> None:
    seed_patient(cli, patient_count=1)
    error = cli.error("patient", "add", "PAT-02", "--incident", "INC-01", "--triage", "delayed")
    assert error == "patient_count_exceeded"
    patient = cli.ok("patient", "show", "PAT-01")
    assert patient["triage"] == "immediate"
    assert patient["status"] == "under_care"
    assert patient["allergies"] == "penicillin"
    assert patient["assessments"] == []


def test_assessment_vitals_are_range_checked(cli: Cli) -> None:
    seed_patient(cli)
    assessment = cli.ok(
        "assessment",
        "add",
        "PAT-01",
        "--assessed-at",
        "2026-12-23T06:15:00",
        "--assessor",
        "M-01",
        "--pulse",
        "88",
        "--spo2",
        "97",
        "--systolic-bp",
        "120",
        "--diastolic-bp",
        "80",
        "--gcs",
        "15",
        "--pain-score",
        "6",
    )
    assert assessment["pulse"] == 88
    assert assessment["spo2"] == 97
    assert assessment["assessor_member_code"] == "M-01"
    assert assessment["breathing_rate"] is None

    # A mistyped pulse is refused, never clamped.
    assert cli.error("assessment", "add", "PAT-01", "--pulse", "720", exit_code=2) == "out_of_range"
    assert (
        cli.error(
            "assessment",
            "add",
            "PAT-01",
            "--systolic-bp",
            "80",
            "--diastolic-bp",
            "120",
            exit_code=2,
        )
        == "bp_inverted"
    )
    assert cli.error("assessment", "add", "PAT-01", exit_code=2) == "no_vitals"
    assert len(cli.ok("assessment", "list", "PAT-01")) == 1


def test_assessor_needs_first_aid(cli: Cli) -> None:
    seed_patient(cli)
    seed_member(cli, "M-02", role="patroller", certs=("patrol",))
    error = cli.error(
        "assessment",
        "add",
        "PAT-01",
        "--assessed-at",
        "2026-12-23T06:15:00",
        "--assessor",
        "M-02",
        "--pulse",
        "80",
    )
    assert error == "certification_not_valid"


def test_treatment_and_handover_close_the_episode(cli: Cli) -> None:
    seed_patient(cli)
    # Medication without a detail record is refused.
    assert (
        cli.error("treatment", "add", "PAT-01", "--kind", "medication", exit_code=2)
        == "missing_field"
    )
    treatment = cli.ok(
        "treatment",
        "add",
        "PAT-01",
        "--kind",
        "splint",
        "--detail",
        "left leg vacuum splint",
        "--treated-at",
        "2026-12-23T06:20:00",
        "--provider",
        "M-01",
    )
    assert treatment["kind"] == "splint"
    assert treatment["provider_member_code"] == "M-01"

    moved = cli.ok("patient", "status", "PAT-01", "transported", "--triage", "delayed")
    assert moved["status"] == "transported"
    assert moved["triage"] == "delayed"
    # Transported patients can still be reassessed.
    cli.ok(
        "assessment",
        "add",
        "PAT-01",
        "--kind",
        "reassessment",
        "--assessed-at",
        "2026-12-23T06:40:00",
        "--pain-score",
        "4",
    )

    handover = cli.ok(
        "handover",
        "add",
        "PAT-01",
        "--destination",
        "ambulance_crew",
        "--receiving-party",
        "Medic 7",
        "--transport-mode",
        "toboggan",
        "--handed-over-at",
        "2026-12-23T07:00:00",
        "--summary",
        "stable, splinted",
    )
    assert handover["destination"] == "ambulance_crew"
    assert cli.ok("patient", "show", "PAT-01")["status"] == "handed_over"
    # The episode is closed: no more care records.
    assert cli.error("treatment", "add", "PAT-01", "--kind", "warming") == "patient_closed"
    assert cli.error("patient", "status", "PAT-01", "under_care") == ("invalid_state_transition")

    summary = cli.ok("patient", "summary")
    assert summary["by_status"] == {"handed_over": 1}
    assert summary["assessments"] == 1
    assert summary["treatments"] == 1
    assert summary["handovers"] == 1
    assert summary["under_care"] == 0
