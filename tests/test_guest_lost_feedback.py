"""Lost and found plus feedback: retention, proof, SLA, earned close."""

from __future__ import annotations

from conftest import Cli, flags
from guest_support import (
    guest_answer,
    guest_error,
    guest_ok,
    seed_feedback,
    seed_guest_base,
    seed_lost,
)


def test_lost_register_valuable_and_retention_exact(cli: Cli) -> None:
    seed_guest_base(cli)
    phone = seed_lost(cli)
    assert phone["kind"] == "phone"
    assert phone["valuable"] is True
    assert phone["retention_days"] == 90
    # 1 January + 90 whole days is 1 April 2026.
    assert phone["retention_until"] == "2026-04-01"
    assert phone["status"] == "stored"
    assert phone["zone_code"] == "LODGE-01"
    glove = seed_lost(
        cli,
        "LF-02",
        kind="glove",
        description="Single red glove",
        detail="Torn thumb seam",
        storage="Lost property bin 3",
        estimated_value_cents="15000",
    )
    assert glove["valuable"] is True  # estimated value reaches 10,000 cents
    assert glove["retention_days"] == 30
    assert glove["retention_until"] == "2026-01-31"
    helmet = seed_lost(
        cli,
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
    rows = guest_ok(cli, "lost-list", "--as-of", "2026-02-15")
    assert [row["code"] for row in rows] == ["LF-01", "LF-02", "LF-03"]
    by_code = {row["code"]: row for row in rows}
    assert by_code["LF-01"]["days_stored"] == 45
    assert by_code["LF-01"]["days_past_retention"] == 0
    assert by_code["LF-01"]["dispose_eligible"] is False
    assert by_code["LF-02"]["days_past_retention"] == 15
    assert by_code["LF-02"]["dispose_eligible"] is True
    valuable = guest_ok(cli, "lost-list", "--valuable-only")
    assert [row["code"] for row in valuable] == ["LF-01", "LF-02"]
    stored = guest_ok(cli, "lost-list", "--kind", "helmet", "--zone", "LODGE-01")
    assert [row["code"] for row in stored] == ["LF-03"]
    found = guest_ok(cli, "lost-list", "--search", "bin 3")
    assert [row["code"] for row in found] == ["LF-02", "LF-03"]


def test_lost_claim_proof_match_and_valuable_return(cli: Cli) -> None:
    seed_guest_base(cli)
    seed_lost(cli)
    guest_error(
        cli,
        "proof_mismatch",
        "lost-claim",
        "LF-01",
        *flags(claimant="Ana Rey", proof="Blue case with stars", at="2026-01-03T09:00"),
    )
    guest_error(
        cli,
        "timestamp_out_of_order",
        "lost-claim",
        "LF-01",
        *flags(claimant="Ana Rey", proof="Lock screen shows a red gondola", at="2025-12-31T09:00"),
        exit_code=2,
    )
    guest_error(cli, "invalid_lost_item_state", "lost-return", "LF-01")
    claimed = guest_ok(
        cli,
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
        cli,
        "invalid_lost_item_state",
        "lost-claim",
        "LF-01",
        *flags(claimant="Ben Osei", proof="Lock screen shows a red gondola"),
    )
    guest_error(
        cli, "item_claimed", "lost-dispose", "LF-01", *flags(method="donated", on="2026-05-01")
    )
    guest_error(
        cli,
        "supervisor_note_required",
        "lost-return",
        "LF-01",
        *flags(at="2026-01-03T10:00"),
        exit_code=2,
    )
    returned = guest_ok(
        cli,
        "lost-return",
        "LF-01",
        *flags(at="2026-01-03T10:00", supervisor_note="Supervisor Dana verified ID"),
    )
    assert returned["status"] == "returned"
    assert returned["returned_at"] == "2026-01-03T10:00:00"
    assert returned["supervisor_note"] == "Supervisor Dana verified ID"


def test_lost_dispose_only_after_retention(cli: Cli) -> None:
    seed_guest_base(cli)
    seed_lost(
        cli,
        "LF-02",
        kind="glove",
        description="Single red glove",
        detail="Torn thumb seam",
        storage="Lost property bin 3",
    )
    guest_error(
        cli,
        "retention_not_elapsed",
        "lost-dispose",
        "LF-02",
        *flags(method="donated", on="2026-01-30"),
    )
    disposed = guest_ok(cli, "lost-dispose", "LF-02", *flags(method="donated", on="2026-01-31"))
    assert disposed["status"] == "disposed"
    assert disposed["disposed_on"] == "2026-01-31"
    assert disposed["disposal_method"] == "donated"
    seed_lost(cli, "LF-09", kind="wallet", description="Brown wallet", detail="Library card inside")
    guest_error(
        cli,
        "supervisor_note_required",
        "lost-dispose",
        "LF-09",
        *flags(method="transferred", on="2026-04-01"),
        exit_code=2,
    )
    wallet = guest_ok(
        cli,
        "lost-dispose",
        "LF-09",
        *flags(
            method="transferred", on="2026-04-01", supervisor_note="Supervisor Dana counted cash"
        ),
    )
    assert wallet["status"] == "disposed"
    guest_error(
        cli,
        "duplicate_lost_item_code",
        "lost-add",
        "LF-09",
        *flags(kind="keys", description="Keys", detail="Blue fob", zone="LODGE-01", storage="Safe"),
    )
    guest_error(
        cli,
        "zone_not_found",
        "lost-add",
        "LF-10",
        *flags(kind="keys", description="Keys", detail="Blue fob", zone="NOPE-01", storage="Safe"),
    )
    guest_error(cli, "lost_item_not_found", "lost-show", "LF-99")


def test_feedback_sla_deadlines_exact_by_severity(cli: Cli) -> None:
    seed_guest_base(cli)
    critical = seed_feedback(cli)
    assert critical["kind"] == "complaint"
    assert critical["status"] == "open"
    assert critical["response_due_at"] == "2026-01-10T11:00:00"
    assert critical["resolution_due_at"] == "2026-01-11T09:00:00"
    assert critical["response_delay_minutes"] is None
    assert critical["response_within_sla"] is None
    low = seed_feedback(cli, "FB-02", severity="low", category="food", channel="survey")
    # Low: 72 response hours and 336 resolution hours from 10 January 09:00.
    assert low["response_due_at"] == "2026-01-13T09:00:00"
    assert low["resolution_due_at"] == "2026-01-24T09:00:00"
    normal = seed_feedback(cli, "FB-03", severity="normal")
    assert normal["response_due_at"] == "2026-01-11T09:00:00"
    assert normal["resolution_due_at"] == "2026-01-17T09:00:00"
    high = seed_feedback(cli, "FB-04", severity="high")
    assert high["response_due_at"] == "2026-01-10T17:00:00"
    assert high["resolution_due_at"] == "2026-01-13T09:00:00"


def test_feedback_respond_escalate_and_earned_close(cli: Cli) -> None:
    seed_guest_base(cli)
    seed_feedback(cli)
    guest_error(cli, "response_required", "feedback-close", "FB-01", *flags(satisfaction_score="4"))
    responded = guest_ok(
        cli,
        "feedback-respond",
        "FB-01",
        *flags(response="Lift team called the guest", at="2026-01-10T10:30"),
    )
    assert responded["status"] == "responded"
    assert responded["response_delay_minutes"] == 90
    assert responded["response_within_sla"] is True
    guest_error(cli, "already_responded", "feedback-respond", "FB-01", *flags(response="Again"))
    guest_error(
        cli,
        "satisfaction_score_required",
        "feedback-close",
        "FB-01",
        *flags(at="2026-01-11T08:00"),
        exit_code=2,
    )
    guest_error(
        cli,
        "out_of_range",
        "feedback-close",
        "FB-01",
        *flags(at="2026-01-11T08:00", satisfaction_score="6"),
        exit_code=2,
    )
    closed = guest_ok(
        cli,
        "feedback-close",
        "FB-01",
        *flags(at="2026-01-11T08:00", satisfaction_score="4"),
    )
    assert closed["status"] == "closed"
    assert closed["satisfaction_score"] == 4
    assert closed["resolution_minutes"] == 1380
    assert closed["closed_within_sla"] is True
    guest_error(cli, "feedback_closed", "feedback-escalate", "FB-01", *flags(reason="Too late"))


def test_feedback_late_response_escalation_limit_and_praise(cli: Cli) -> None:
    seed_guest_base(cli)
    seed_feedback(cli, "FB-05", severity="high")
    for level in (1, 2, 3):
        escalated = guest_ok(
            cli,
            "feedback-escalate",
            "FB-05",
            *flags(reason=f"Escalation {level}", at="2026-01-10T12:00"),
        )
        assert escalated["escalation_level"] == level
        assert escalated["status"] == "escalated"
    guest_error(
        cli, "escalation_limit_reached", "feedback-escalate", "FB-05", *flags(reason="Fourth")
    )
    late = guest_ok(
        cli,
        "feedback-respond",
        "FB-05",
        *flags(response="Sorry for the wait", at="2026-01-10T18:45"),
    )
    assert late["response_delay_minutes"] == 585
    assert late["response_within_sla"] is False
    assert late["escalation_level"] == 3
    praise = seed_feedback(
        cli,
        "FB-06",
        kind="praise",
        category="staff",
        severity="low",
        summary="Patroller helped our daughter",
    )
    assert praise["kind"] == "praise"
    closed = guest_ok(cli, "feedback-close", "FB-06", *flags(at="2026-01-10T15:00"))
    assert closed["status"] == "closed"
    assert closed["satisfaction_score"] is None
    assert closed["resolution_minutes"] == 360


def test_feedback_overdue_only_exit_codes(cli: Cli) -> None:
    seed_guest_base(cli)
    seed_feedback(cli)
    seed_feedback(cli, "FB-02", severity="low")
    quiet = guest_answer(cli, 0, "feedback-list", "--overdue-only", "--as-of", "2026-01-10T10:00")
    assert quiet == []
    overdue = guest_answer(cli, 1, "feedback-list", "--overdue-only", "--as-of", "2026-01-10T12:00")
    assert [row["code"] for row in overdue] == ["FB-01"]
    guest_ok(
        cli,
        "feedback-respond",
        "FB-01",
        *flags(response="Called", at="2026-01-10T12:30"),
    )
    still = guest_answer(cli, 1, "feedback-list", "--overdue-only", "--as-of", "2026-01-12T09:00")
    assert [row["code"] for row in still] == ["FB-01"]
    listed = guest_ok(cli, "feedback-list", "--severity", "low", "--search", "Ana")
    assert [row["code"] for row in listed] == ["FB-02"]
    guest_error(cli, "feedback_not_found", "feedback-show", "FB-99")
    guest_error(
        cli,
        "duplicate_feedback_code",
        "feedback-add",
        "FB-01",
        *flags(channel="phone", category="staff", guest="Ana Rey", summary="Again"),
    )
