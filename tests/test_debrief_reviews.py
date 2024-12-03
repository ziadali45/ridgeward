"""Action reviews: reviewer rules, verdicts, and history."""

from conftest import Cli, answer, flags
from debrief_support import add_action


def _review(
    cli: Cli,
    *,
    action: str = "ACT-01",
    reviewer: str = "M-FAC",
    verdict: str = "on_track",
    reviewed_at: str = "2026-01-20T10:00",
    note: str | None = None,
) -> object:
    return cli.ok(
        "debrief",
        "review-add",
        *flags(
            action=action,
            reviewer=reviewer,
            verdict=verdict,
            reviewed_at=reviewed_at,
            note=note,
        ),
    )


def test_review_exact_record_and_history(held: Cli) -> None:
    add_action(held)
    first = _review(held, verdict="at_risk", note="Waiting on the vendor")
    assert first == {
        "id": 1,
        "action_code": "ACT-01",
        "reviewer_code": "M-FAC",
        "reviewed_at": "2026-01-20T10:00:00",
        "verdict": "at_risk",
        "note": "Waiting on the vendor",
    }
    _review(
        held,
        reviewer="M-LEAD",
        verdict="on_track",
        reviewed_at="2026-01-27T10:00",
        note="Vendor shipped",
    )
    history = held.ok("debrief", "review-list", "--action", "ACT-01")
    assert [(row["reviewer_code"], row["verdict"]) for row in history] == [
        ("M-FAC", "at_risk"),
        ("M-LEAD", "on_track"),
    ]
    listed = held.ok("debrief", "action-list", "--debrief", "DB-01")
    assert listed[0]["latest_verdict"] == "on_track"
    assert listed[0]["last_reviewed_at"] == "2026-01-27T10:00:00"
    assert listed[0]["review_count"] == 2
    assert listed[0]["blocked"] is False


def test_reviewer_must_not_be_owner(held: Cli) -> None:
    add_action(held, owner="M-OWN")
    code = held.error(
        "debrief",
        "review-add",
        *flags(action="ACT-01", reviewer="M-OWN", verdict="on_track"),
    )
    assert code == "reviewer_is_owner"
    assert held.ok("debrief", "review-list", "--action", "ACT-01") == []


def test_review_of_terminal_action_refused(held: Cli) -> None:
    add_action(held)
    held.ok(
        "debrief",
        "action-advance",
        "ACT-01",
        "done",
        *flags(evidence="Installed", completed_on="2026-01-28"),
    )
    code = held.error(
        "debrief",
        "review-add",
        *flags(action="ACT-01", reviewer="M-FAC", verdict="on_track"),
    )
    assert code == "action_terminal"
    missing = held.error("debrief", "review-list", "--action", "ACT-99")
    assert missing == "action_not_found"
    future = held.validation_error(
        "debrief",
        "review-add",
        *flags(
            action="ACT-01",
            reviewer="M-FAC",
            verdict="blocked",
            reviewed_at="2999-01-20T10:00",
        ),
    )
    assert future == "date_in_future"


def test_blocked_verdict_flags_at_risk(held: Cli) -> None:
    add_action(held, "ACT-01", due_on="2026-03-01", title="Blocked but not overdue")
    add_action(held, "ACT-02", due_on="2026-03-01", title="Healthy action")
    _review(held, verdict="blocked", note="Permit refused")
    _review(held, action="ACT-02", verdict="on_track")
    report = answer(held, 1, "debrief", "action-overdue", "--as-of", "2026-01-31")
    assert report["overdue_count"] == 0
    assert report["at_risk_count"] == 1
    assert [row["code"] for row in report["at_risk"]] == ["ACT-01"]
    assert report["at_risk"][0]["blocked"] is True
    assert report["at_risk"][0]["latest_verdict"] == "blocked"
    _review(
        held, verdict="on_track", reviewed_at="2026-01-30T10:00", note="Permit granted on appeal"
    )
    cleared = answer(held, 0, "debrief", "action-overdue", "--as-of", "2026-01-31")
    assert cleared["at_risk_count"] == 0
    assert cleared["at_risk"] == []
