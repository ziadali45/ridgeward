"""Avalanche forecast publication: publish gates, supersede, and expiry."""

from __future__ import annotations

from conftest import Cli, flags
from test_forecast_bulletins import (
    AT,
    WINDOW,
    add_evidence,
    add_problem,
    adjacent_bulletin,
    draft,
    evidence_error,
    fill,
    problem_error,
    publish,
    publish_error,
    published_bulletin,
    rate,
)


def test_publish_gates_in_order(forecast_cli: Cli) -> None:
    forecast_cli.ok("member", "add", "M-03", *flags(name="On leave", role="lead", status="leave"))
    draft(forecast_cli)
    # Drafts cannot skip review even with a reviewer named.
    assert publish_error(forecast_cli, "M-02") == ("invalid_state_transition")
    forecast_cli.ok("forecast", "advance", "B-01", "in_review")
    assert publish_error(forecast_cli, "M-02") == "rating_required"
    rate(forecast_cli)
    assert publish_error(forecast_cli, "M-02") == "problem_statement_required"
    add_problem(forecast_cli)
    assert publish_error(forecast_cli, "M-02") == "evidence_required"
    add_evidence(forecast_cli)
    assert publish_error(forecast_cli, "M-01") == "reviewer_is_author"
    assert publish_error(forecast_cli, "M-03") == "reviewer_not_active"
    assert publish_error(forecast_cli, "M-99") == "member_not_found"
    published = forecast_cli.ok("forecast", "publish", "B-01", "--reviewer", "M-02")
    assert published["status"] == "published"
    assert published["reviewer_code"] == "M-02"
    assert published["published_at"] is not None
    assert published["overall_danger"] == 3
    assert published["danger_label"] == "considerable"


def test_publish_with_no_problem_statement(forecast_cli: Cli) -> None:
    draft(forecast_cli, no_problem="No avalanche problems identified; snowpack is well bonded.")
    rate(forecast_cli, level=1)
    add_evidence(forecast_cli)
    published = publish(forecast_cli)
    assert published["danger_label"] == "low"
    public = forecast_cli.ok("forecast", "current", "--region", "FR-01", "--at", AT, "--public")
    assert public["problems"] == []
    assert "well bonded" in public["no_problem_statement"]


def test_suspended_region_cannot_publish(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    fill(forecast_cli)
    forecast_cli.ok("forecast", "region-status", "FR-01", "suspended")
    forecast_cli.ok("forecast", "advance", "B-01", "in_review")
    assert publish_error(forecast_cli, "M-02") == "region_suspended"
    forecast_cli.ok("forecast", "region-status", "FR-01", "active")
    assert (
        forecast_cli.ok("forecast", "publish", "B-01", "--reviewer", "M-02")["status"]
        == "published"
    )


def test_publish_elapsed_window_refused(forecast_cli: Cli) -> None:
    draft(
        forecast_cli,
        valid_from="2020-01-10T06:00:00",
        valid_until="2020-01-11T06:00:00",
    )
    rate(forecast_cli)
    add_problem(forecast_cli)
    add_evidence(forecast_cli, observed="2020-01-09T10:00:00")
    forecast_cli.ok("forecast", "advance", "B-01", "in_review")
    assert publish_error(forecast_cli, "M-02") == "bulletin_window_elapsed"


def test_overlapping_publication_refused_adjacent_allowed(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli, "B-01")
    draft(forecast_cli, "B-02", valid_from="2027-01-10T18:00:00", valid_until="2027-01-11T18:00:00")
    fill(forecast_cli, "B-02")
    forecast_cli.ok("forecast", "advance", "B-02", "in_review")
    assert (
        forecast_cli.error("forecast", "publish", "B-02", "--reviewer", "M-02")
        == "bulletin_overlap"
    )
    # A window starting exactly when the live one ends does not overlap.
    draft(forecast_cli, "B-03", valid_from="2027-01-11T06:00:00", valid_until="2027-01-12T06:00:00")
    rate(forecast_cli, "B-03", level=2)
    add_problem(forecast_cli, "B-03", type="storm_slab")
    add_evidence(forecast_cli, "B-03", observed="2027-01-10T10:00:00")
    assert publish(forecast_cli, "B-03")["status"] == "published"


def test_supersede_links_and_switches_current(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli, "B-01")
    draft(
        forecast_cli,
        "B-02",
        valid_from="2027-01-10T18:00:00",
        valid_until="2027-01-11T18:00:00",
        headline="Danger rising faster than expected",
    )
    rate(forecast_cli, "B-02", level=4)
    add_problem(forecast_cli, "B-02", type="persistent_slab", size="3")
    add_evidence(forecast_cli, "B-02", observed="2027-01-10T16:00:00")
    forecast_cli.ok("forecast", "advance", "B-02", "in_review")
    replacement = forecast_cli.ok(
        "forecast", "supersede", "B-01", *flags(**{"with": "B-02"}, reviewer="M-02")
    )
    assert replacement["status"] == "published"
    assert replacement["supersedes_code"] == "B-01"
    old = forecast_cli.ok("forecast", "show", "B-01")
    assert old["status"] == "superseded"
    assert old["superseded_by_code"] == "B-02"
    current = forecast_cli.ok(
        "forecast", "current", "--region", "FR-01", "--at", "2027-01-10T20:00:00"
    )
    assert current["current"]["code"] == "B-02"
    assert current["current"]["overall_danger"] == 4


def test_supersede_refusals(forecast_cli: Cli) -> None:
    forecast_cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    published_bulletin(forecast_cli, "B-01")
    draft(forecast_cli, "B-02")  # still a draft, and the target below is not published either
    assert (
        forecast_cli.error(
            "forecast", "supersede", "B-02", *flags(**{"with": "B-01"}, reviewer="M-02")
        )
        == "bulletin_not_published"
    )
    draft(forecast_cli, "B-03", region="FR-02")
    fill(forecast_cli, "B-03")
    forecast_cli.ok("forecast", "advance", "B-03", "in_review")
    assert (
        forecast_cli.error(
            "forecast", "supersede", "B-01", *flags(**{"with": "B-03"}, reviewer="M-02")
        )
        == "supersede_region_mismatch"
    )
    draft(forecast_cli, "B-04", valid_from="2027-01-12T06:00:00", valid_until="2027-01-13T06:00:00")
    rate(forecast_cli, "B-04", level=2)
    add_problem(forecast_cli, "B-04")
    add_evidence(forecast_cli, "B-04", observed="2027-01-11T10:00:00")
    forecast_cli.ok("forecast", "advance", "B-04", "in_review")
    assert (
        forecast_cli.error(
            "forecast", "supersede", "B-01", *flags(**{"with": "B-04"}, reviewer="M-02")
        )
        == "supersede_window_disjoint"
    )


def test_published_content_is_locked(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli)
    problem_id = forecast_cli.ok("forecast", "show", "B-01")["problems"][0]["id"]
    assert (
        forecast_cli.error("forecast", "rating-set", "B-01", *flags(band="alpine", level="5"))
        == "bulletin_locked"
    )
    glide = {"type": "glide", "elevation_min_m": "1800", "likelihood": "unlikely"}
    assert problem_error(forecast_cli, exit_code=1, size="3", **glide) == "bulletin_locked"
    assert (
        forecast_cli.error("forecast", "problem-remove", "B-01", str(problem_id))
        == "bulletin_locked"
    )
    assert evidence_error(forecast_cli, "2027-01-10T08:00:00", "Late note") == "bulletin_locked"
    assert (
        forecast_cli.error("forecast", "update", "B-01", "--headline", "Rewritten")
        == "bulletin_locked"
    )
    # The public record still shows exactly what was published.
    show = forecast_cli.ok("forecast", "show", "B-01")
    assert show["headline"] == "Wind slab building on lee aspects"
    assert show["overall_danger"] == 3


def test_expire_published_bulletin(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli)
    expired = forecast_cli.ok("forecast", "advance", "B-01", "expired")
    assert expired["status"] == "expired"
    code, answer, _ = forecast_cli.json("forecast", "current", "--region", "FR-01", "--at", AT)
    assert code == 1
    assert answer["last_published"] == {
        "code": "B-01",
        "status": "expired",
        "valid_from": WINDOW["valid_from"],
        "valid_until": WINDOW["valid_until"],
    }
    assert (
        forecast_cli.error("forecast", "advance", "B-01", "in_review") == "invalid_state_transition"
    )


def test_expire_sweep_is_idempotent(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli, "B-01")
    adjacent_bulletin(forecast_cli)
    # Nothing has run out yet at midday on the first day.
    quiet = forecast_cli.ok("forecast", "expire", "--at", AT)
    assert quiet == {"at": AT, "expired": [], "count": 0}
    code, swept, _ = forecast_cli.json("forecast", "expire", "--at", "2027-01-11T06:00:00")
    assert code == 1  # a bulletin ended: a negative answer for coverage
    assert swept["expired"] == ["B-01"]
    assert swept["count"] == 1
    assert forecast_cli.ok("forecast", "show", "B-01")["status"] == "expired"
    assert forecast_cli.ok("forecast", "show", "B-02")["status"] == "published"
    # Running the sweep again changes nothing.
    again = forecast_cli.ok("forecast", "expire", "--at", "2027-01-11T06:00:00")
    assert again["count"] == 0
    entries = forecast_cli.ok("audit", "list", "--entity", "forecast_bulletin")
    assert entries[0]["action"] == "expire"
    assert entries[0]["detail"] == {"at": "2027-01-11T06:00:00", "code": "B-01"}
