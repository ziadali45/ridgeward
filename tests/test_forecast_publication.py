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
    seed_forecast,
)


def test_publish_gates_in_order(cli: Cli) -> None:
    seed_forecast(cli)
    cli.ok("member", "add", "M-03", *flags(name="On leave", role="lead", status="leave"))
    draft(cli)
    # Drafts cannot skip review even with a reviewer named.
    assert publish_error(cli, "M-02") == ("invalid_state_transition")
    cli.ok("forecast", "advance", "B-01", "in_review")
    assert publish_error(cli, "M-02") == "rating_required"
    rate(cli)
    assert publish_error(cli, "M-02") == "problem_statement_required"
    add_problem(cli)
    assert publish_error(cli, "M-02") == "evidence_required"
    add_evidence(cli)
    assert publish_error(cli, "M-01") == "reviewer_is_author"
    assert publish_error(cli, "M-03") == "reviewer_not_active"
    assert publish_error(cli, "M-99") == "member_not_found"
    published = cli.ok("forecast", "publish", "B-01", "--reviewer", "M-02")
    assert published["status"] == "published"
    assert published["reviewer_code"] == "M-02"
    assert published["published_at"] is not None
    assert published["overall_danger"] == 3
    assert published["danger_label"] == "considerable"


def test_publish_with_no_problem_statement(cli: Cli) -> None:
    seed_forecast(cli)
    draft(cli, no_problem="No avalanche problems identified; snowpack is well bonded.")
    rate(cli, level=1)
    add_evidence(cli)
    published = publish(cli)
    assert published["danger_label"] == "low"
    public = cli.ok("forecast", "current", "--region", "FR-01", "--at", AT, "--public")
    assert public["problems"] == []
    assert "well bonded" in public["no_problem_statement"]


def test_suspended_region_cannot_publish(cli: Cli) -> None:
    seed_forecast(cli)
    draft(cli)
    fill(cli)
    cli.ok("forecast", "region-status", "FR-01", "suspended")
    cli.ok("forecast", "advance", "B-01", "in_review")
    assert publish_error(cli, "M-02") == "region_suspended"
    cli.ok("forecast", "region-status", "FR-01", "active")
    assert cli.ok("forecast", "publish", "B-01", "--reviewer", "M-02")["status"] == "published"


def test_publish_elapsed_window_refused(cli: Cli) -> None:
    seed_forecast(cli)
    draft(
        cli,
        valid_from="2020-01-10T06:00:00",
        valid_until="2020-01-11T06:00:00",
    )
    rate(cli)
    add_problem(cli)
    add_evidence(cli, observed="2020-01-09T10:00:00")
    cli.ok("forecast", "advance", "B-01", "in_review")
    assert publish_error(cli, "M-02") == "bulletin_window_elapsed"


def test_overlapping_publication_refused_adjacent_allowed(cli: Cli) -> None:
    seed_forecast(cli)
    published_bulletin(cli, "B-01")
    draft(cli, "B-02", valid_from="2027-01-10T18:00:00", valid_until="2027-01-11T18:00:00")
    fill(cli, "B-02")
    cli.ok("forecast", "advance", "B-02", "in_review")
    assert cli.error("forecast", "publish", "B-02", "--reviewer", "M-02") == "bulletin_overlap"
    # A window starting exactly when the live one ends does not overlap.
    draft(cli, "B-03", valid_from="2027-01-11T06:00:00", valid_until="2027-01-12T06:00:00")
    rate(cli, "B-03", level=2)
    add_problem(cli, "B-03", type="storm_slab")
    add_evidence(cli, "B-03", observed="2027-01-10T10:00:00")
    assert publish(cli, "B-03")["status"] == "published"


def test_supersede_links_and_switches_current(cli: Cli) -> None:
    seed_forecast(cli)
    published_bulletin(cli, "B-01")
    draft(
        cli,
        "B-02",
        valid_from="2027-01-10T18:00:00",
        valid_until="2027-01-11T18:00:00",
        headline="Danger rising faster than expected",
    )
    rate(cli, "B-02", level=4)
    add_problem(cli, "B-02", type="persistent_slab", size="3")
    add_evidence(cli, "B-02", observed="2027-01-10T16:00:00")
    cli.ok("forecast", "advance", "B-02", "in_review")
    replacement = cli.ok(
        "forecast", "supersede", "B-01", *flags(**{"with": "B-02"}, reviewer="M-02")
    )
    assert replacement["status"] == "published"
    assert replacement["supersedes_code"] == "B-01"
    old = cli.ok("forecast", "show", "B-01")
    assert old["status"] == "superseded"
    assert old["superseded_by_code"] == "B-02"
    current = cli.ok("forecast", "current", "--region", "FR-01", "--at", "2027-01-10T20:00:00")
    assert current["current"]["code"] == "B-02"
    assert current["current"]["overall_danger"] == 4


def test_supersede_refusals(cli: Cli) -> None:
    seed_forecast(cli)
    cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    published_bulletin(cli, "B-01")
    draft(cli, "B-02")  # still a draft, and the target below is not published either
    assert (
        cli.error("forecast", "supersede", "B-02", *flags(**{"with": "B-01"}, reviewer="M-02"))
        == "bulletin_not_published"
    )
    draft(cli, "B-03", region="FR-02")
    fill(cli, "B-03")
    cli.ok("forecast", "advance", "B-03", "in_review")
    assert (
        cli.error("forecast", "supersede", "B-01", *flags(**{"with": "B-03"}, reviewer="M-02"))
        == "supersede_region_mismatch"
    )
    draft(cli, "B-04", valid_from="2027-01-12T06:00:00", valid_until="2027-01-13T06:00:00")
    rate(cli, "B-04", level=2)
    add_problem(cli, "B-04")
    add_evidence(cli, "B-04", observed="2027-01-11T10:00:00")
    cli.ok("forecast", "advance", "B-04", "in_review")
    assert (
        cli.error("forecast", "supersede", "B-01", *flags(**{"with": "B-04"}, reviewer="M-02"))
        == "supersede_window_disjoint"
    )


def test_published_content_is_locked(cli: Cli) -> None:
    seed_forecast(cli)
    published_bulletin(cli)
    problem_id = cli.ok("forecast", "show", "B-01")["problems"][0]["id"]
    assert (
        cli.error("forecast", "rating-set", "B-01", *flags(band="alpine", level="5"))
        == "bulletin_locked"
    )
    glide = {"type": "glide", "elevation_min_m": "1800", "likelihood": "unlikely"}
    assert problem_error(cli, exit_code=1, size="3", **glide) == "bulletin_locked"
    assert cli.error("forecast", "problem-remove", "B-01", str(problem_id)) == "bulletin_locked"
    assert evidence_error(cli, "2027-01-10T08:00:00", "Late note") == "bulletin_locked"
    assert cli.error("forecast", "update", "B-01", "--headline", "Rewritten") == "bulletin_locked"
    # The public record still shows exactly what was published.
    show = cli.ok("forecast", "show", "B-01")
    assert show["headline"] == "Wind slab building on lee aspects"
    assert show["overall_danger"] == 3


def test_expire_published_bulletin(cli: Cli) -> None:
    seed_forecast(cli)
    published_bulletin(cli)
    expired = cli.ok("forecast", "advance", "B-01", "expired")
    assert expired["status"] == "expired"
    code, answer, _ = cli.json("forecast", "current", "--region", "FR-01", "--at", AT)
    assert code == 1
    assert answer["last_published"] == {
        "code": "B-01",
        "status": "expired",
        "valid_from": WINDOW["valid_from"],
        "valid_until": WINDOW["valid_until"],
    }
    assert cli.error("forecast", "advance", "B-01", "in_review") == "invalid_state_transition"


def test_expire_sweep_is_idempotent(cli: Cli) -> None:
    seed_forecast(cli)
    published_bulletin(cli, "B-01")
    adjacent_bulletin(cli)
    # Nothing has run out yet at midday on the first day.
    quiet = cli.ok("forecast", "expire", "--at", AT)
    assert quiet == {"at": AT, "expired": [], "count": 0}
    code, swept, _ = cli.json("forecast", "expire", "--at", "2027-01-11T06:00:00")
    assert code == 1  # a bulletin ended: a negative answer for coverage
    assert swept["expired"] == ["B-01"]
    assert swept["count"] == 1
    assert cli.ok("forecast", "show", "B-01")["status"] == "expired"
    assert cli.ok("forecast", "show", "B-02")["status"] == "published"
    # Running the sweep again changes nothing.
    again = cli.ok("forecast", "expire", "--at", "2027-01-11T06:00:00")
    assert again["count"] == 0
    entries = cli.ok("audit", "list", "--entity", "forecast_bulletin")
    assert entries[0]["action"] == "expire"
    assert entries[0]["detail"] == {"at": "2027-01-11T06:00:00", "code": "B-01"}
