"""Lost and found plus feedback: retention, proof, SLA, earned close."""

from __future__ import annotations

from conftest import Cli, flags
from guest_support import (
    close_scored,
    guest_answer,
    guest_error,
    guest_ok,
    respond,
    seed_feedback,
    seed_glove,
    seed_lost,
)


def test_lost_register_valuable_and_retention_exact(guest_cli: Cli) -> None:
    phone = seed_lost(guest_cli)
    assert phone["kind"] == "phone"
    assert phone["valuable"] is True
    assert phone["retention_days"] == 90
    # 1 January + 90 whole days is 1 April 2026.
    assert phone["retention_until"] == "2026-04-01"
    assert phone["status"] == "stored"
    assert phone["zone_code"] == "LODGE-01"
    glove = seed_glove(guest_cli, estimated_value_cents="15000")
    assert glove["valuable"] is True  # estimated value reaches 10,000 cents
    assert glove["retention_days"] == 30
    assert glove["retention_until"] == "2026-01-31"
    helmet = seed_lost(
        guest_cli,
        "LF-03",
        kind="helmet",
        description="Blue helmet",
        detail="Sticker of a fox",
        storage="Lost property bin 3",
        estimated_value_cents="9999",
        retention_days="10",
    )
    assert helmet["valuable"] is False
    assert helmet["retention_until"] == "2026-01-11"
    rows = guest_ok(guest_cli, "lost-list", "--as-of", "2026-02-15")
    assert [row["code"] for row in rows] == ["LF-01", "LF-02", "LF-03"]
    by_code = {row["code"]: row for row in rows}
    assert by_code["LF-01"]["days_stored"] == 45
    assert by_code["LF-01"]["days_past_retention"] == 0
    assert by_code["LF-01"]["dispose_eligible"] is False
    assert by_code["LF-02"]["days_past_retention"] == 15
    assert by_code["LF-02"]["dispose_eligible"] is True
    valuable = guest_ok(guest_cli, "lost-list", "--valuable-only")
    assert [row["code"] for row in valuable] == ["LF-01", "LF-02"]
    stored = guest_ok(guest_cli, "lost-list", "--kind", "helmet", "--zone", "LODGE-01")
    assert [row["code"] for row in stored] == ["LF-03"]
    found = guest_ok(guest_cli, "lost-list", "--search", "bin 3")
    assert [row["code"] for row in found] == ["LF-02", "LF-03"]


def test_lost_claim_proof_match_and_valuable_return(guest_cli: Cli) -> None:
    seed_lost(guest_cli)
    guest_error(
        guest_cli,
        "proof_mismatch",
        "lost-claim",
        "LF-01",
        *flags(claimant="Ana Rey", proof="Blue case with stars", at="2026-01-03T09:00"),
    )
    guest_error(
        guest_cli,
        "timestamp_out_of_order",
        "lost-claim",
        "LF-01",
        *flags(claimant="Ana Rey", proof="Lock screen shows a red gondola", at="2025-12-31T09:00"),
        exit_code=2,
    )
    guest_error(guest_cli, "invalid_lost_item_state", "lost-return", "LF-01")
    claimed = guest_ok(
        guest_cli,
        "lost-claim",
        "LF-01",
        *flags(
            claimant="Ana Rey", proof="  lock screen   shows a RED gondola ", at="2026-01-03T09:00"
        ),
    )
    assert claimed["status"] == "claimed"
    assert claimed["claimant_name"] == "Ana Rey"
    assert claimed["claimed_at"] == "2026-01-03T09:00:00"
    guest_error(
        guest_cli,
        "invalid_lost_item_state",
        "lost-claim",
        "LF-01",
        *flags(claimant="Ben Osei", proof="Lock screen shows a red gondola"),
    )
    guest_error(
        guest_cli,
        "item_claimed",
        "lost-dispose",
        "LF-01",
        *flags(method="donated", on="2026-05-01"),
    )
    guest_error(
        guest_cli,
        "supervisor_note_required",
        "lost-return",
        "LF-01",
        *flags(at="2026-01-03T10:00"),
        exit_code=2,
    )
    returned = guest_ok(
        guest_cli,
        "lost-return",
        "LF-01",
        *flags(at="2026-01-03T10:00", supervisor_note="Supervisor Dana verified ID"),
    )
    assert returned["status"] == "returned"
    assert returned["returned_at"] == "2026-01-03T10:00:00"
    assert returned["supervisor_note"] == "Supervisor Dana verified ID"


def test_lost_dispose_only_after_retention(guest_cli: Cli) -> None:
    seed_glove(guest_cli)
    guest_error(
        guest_cli,
        "retention_not_elapsed",
        "lost-dispose",
        "LF-02",
        *flags(method="donated", on="2026-01-30"),
    )
    disposed = guest_ok(
        guest_cli, "lost-dispose", "LF-02", *flags(method="donated", on="2026-01-31")
    )
    assert disposed["status"] == "disposed"
    assert disposed["disposed_on"] == "2026-01-31"
    assert disposed["disposal_method"] == "donated"
    seed_lost(
        guest_cli, "LF-09", kind="wallet", description="Brown wallet", detail="Library card inside"
    )
    guest_error(
        guest_cli,
        "supervisor_note_required",
        "lost-dispose",
        "LF-09",
        *flags(method="transferred", on="2026-04-01"),
        exit_code=2,
    )
    wallet = guest_ok(
        guest_cli,
        "lost-dispose",
        "LF-09",
        *flags(
            method="transferred", on="2026-04-01", supervisor_note="Supervisor Dana counted cash"
        ),
    )
    assert wallet["status"] == "disposed"
    guest_error(
        guest_cli,
        "duplicate_lost_item_code",
        "lost-add",
        "LF-09",
        *flags(kind="keys", description="Keys", detail="Blue fob", zone="LODGE-01", storage="Safe"),
    )
    guest_error(
        guest_cli,
        "zone_not_found",
        "lost-add",
        "LF-10",
        *flags(kind="keys", description="Keys", detail="Blue fob", zone="NOPE-01", storage="Safe"),
    )
    guest_error(guest_cli, "lost_item_not_found", "lost-show", "LF-99")


def test_feedback_sla_deadlines_exact_by_severity(guest_cli: Cli) -> None:
    # Response/resolution SLA hours from 10 January 09:00, by severity:
    # critical 2/24, high 8/72, normal 24/168, low 72/336.
    cases = (
        ("FB-01", "critical", "2026-01-10T11:00:00", "2026-01-11T09:00:00"),
        ("FB-04", "high", "2026-01-10T17:00:00", "2026-01-13T09:00:00"),
        ("FB-03", "normal", "2026-01-11T09:00:00", "2026-01-17T09:00:00"),
        ("FB-02", "low", "2026-01-13T09:00:00", "2026-01-24T09:00:00"),
    )
    for code, severity, response_due, resolution_due in cases:
        report = seed_feedback(guest_cli, code, severity=severity)
        assert report["kind"] == "complaint"
        assert report["status"] == "open"
        assert report["response_due_at"] == response_due
        assert report["resolution_due_at"] == resolution_due
        assert report["response_delay_minutes"] is None
        assert report["response_within_sla"] is None


def test_feedback_respond_escalate_and_earned_close(guest_cli: Cli) -> None:
    seed_feedback(guest_cli)
    guest_error(
        guest_cli, "response_required", "feedback-close", "FB-01", *flags(satisfaction_score="4")
    )
    responded = respond(guest_cli, "FB-01", "2026-01-10T10:30", "Lift team called the guest")
    assert responded["status"] == "responded"
    assert responded["response_delay_minutes"] == 90
    assert responded["response_within_sla"] is True
    guest_error(
        guest_cli, "already_responded", "feedback-respond", "FB-01", *flags(response="Again")
    )
    guest_error(
        guest_cli,
        "satisfaction_score_required",
        "feedback-close",
        "FB-01",
        *flags(at="2026-01-11T08:00"),
        exit_code=2,
    )
    guest_error(
        guest_cli,
        "out_of_range",
        "feedback-close",
        "FB-01",
        *flags(at="2026-01-11T08:00", satisfaction_score="6"),
        exit_code=2,
    )
    closed = close_scored(guest_cli, "FB-01", "2026-01-11T08:00", "4")
    assert closed["status"] == "closed"
    assert closed["satisfaction_score"] == 4
    assert closed["resolution_minutes"] == 1380
    assert closed["closed_within_sla"] is True
    guest_error(
        guest_cli, "feedback_closed", "feedback-escalate", "FB-01", *flags(reason="Too late")
    )


def test_feedback_late_response_escalation_limit_and_praise(guest_cli: Cli) -> None:
    seed_feedback(guest_cli, "FB-05", severity="high")
    for level in (1, 2, 3):
        escalated = guest_ok(
            guest_cli,
            "feedback-escalate",
            "FB-05",
            *flags(reason=f"Escalation {level}", at="2026-01-10T12:00"),
        )
        assert escalated["escalation_level"] == level
        assert escalated["status"] == "escalated"
    guest_error(
        guest_cli, "escalation_limit_reached", "feedback-escalate", "FB-05", *flags(reason="Fourth")
    )
    late = respond(guest_cli, "FB-05", "2026-01-10T18:45", "Sorry for the wait")
    assert late["response_delay_minutes"] == 585
    assert late["response_within_sla"] is False
    assert late["escalation_level"] == 3
    praise = seed_feedback(
        guest_cli,
        "FB-06",
        kind="praise",
        category="staff",
        severity="low",
        summary="Patroller helped our daughter",
    )
    assert praise["kind"] == "praise"
    closed = guest_ok(guest_cli, "feedback-close", "FB-06", *flags(at="2026-01-10T15:00"))
    assert closed["status"] == "closed"
    assert closed["satisfaction_score"] is None
    assert closed["resolution_minutes"] == 360


def test_feedback_overdue_only_exit_codes(guest_cli: Cli) -> None:
    seed_feedback(guest_cli)
    seed_feedback(guest_cli, "FB-02", severity="low")
    quiet = guest_answer(
        guest_cli, 0, "feedback-list", "--overdue-only", "--as-of", "2026-01-10T10:00"
    )
    assert quiet == []
    overdue = guest_answer(
        guest_cli, 1, "feedback-list", "--overdue-only", "--as-of", "2026-01-10T12:00"
    )
    assert [row["code"] for row in overdue] == ["FB-01"]
    respond(guest_cli, "FB-01", "2026-01-10T12:30", "Called")
    still = guest_answer(
        guest_cli, 1, "feedback-list", "--overdue-only", "--as-of", "2026-01-12T09:00"
    )
    assert [row["code"] for row in still] == ["FB-01"]
    listed = guest_ok(guest_cli, "feedback-list", "--severity", "low", "--search", "Ana")
    assert [row["code"] for row in listed] == ["FB-02"]
    guest_error(guest_cli, "feedback_not_found", "feedback-show", "FB-99")
    guest_error(
        guest_cli,
        "duplicate_feedback_code",
        "feedback-add",
        "FB-01",
        *flags(channel="phone", category="staff", guest="Ana Rey", summary="Again"),
    )
