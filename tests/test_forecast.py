"""Avalanche forecast: regions, bulletin lifecycle, publish gates, reports."""

from __future__ import annotations

from conftest import Cli, flags, seed_member, seed_zone

WINDOW = {"valid_from": "2027-01-10T06:00:00", "valid_until": "2027-01-11T06:00:00"}
AT = "2027-01-10T12:00:00"


def seed_forecast(cli: Cli) -> None:
    seed_member(cli, "M-01", certs=())
    seed_member(cli, "M-02", certs=())
    cli.ok("forecast", "region-add", "FR-01", "--name", "North Alps")


def draft(cli: Cli, code: str = "B-01", **overrides: str) -> dict[str, object]:
    values = {
        "region": "FR-01",
        "author": "M-01",
        "headline": "Wind slab building on lee aspects",
        "summary": "Fresh wind snow over a weak layer.",
        **WINDOW,
        **overrides,
    }
    payload = cli.ok("forecast", "add", code, *flags(**values))
    assert isinstance(payload, dict)
    return payload


def rate(cli: Cli, code: str = "B-01", band: str = "alpine", level: int = 3) -> object:
    return cli.ok(
        "forecast", "rating-set", code, *flags(band=band, level=str(level), trend="rising")
    )


def add_problem(cli: Cli, code: str = "B-01", **overrides: str) -> dict[str, object]:
    values = {
        "type": "wind_slab",
        "aspects": "NE,E,N",
        "elevation_min_m": "2200",
        "elevation_max_m": "3200",
        "likelihood": "likely",
        "size": "2",
        "advice": "Avoid lee slopes above 2200m.",
        **overrides,
    }
    payload = cli.ok("forecast", "problem-add", code, *flags(**values))
    assert isinstance(payload, dict)
    return payload


def add_evidence(cli: Cli, code: str = "B-01", observed: str = "2027-01-09T10:00:00") -> object:
    return cli.ok(
        "forecast",
        "evidence-add",
        code,
        *flags(kind="snowpack", summary="CT12 on buried facets", observed_at=observed),
    )


def draft_error(cli: Cli, code: str = "B-02", exit_code: int = 1, **overrides: str) -> str:
    values = {
        "region": "FR-01",
        "author": "M-01",
        "headline": "H",
        "summary": "S",
        **WINDOW,
        **overrides,
    }
    return cli.error("forecast", "add", code, *flags(**values), exit_code=exit_code)


def problem_error(cli: Cli, code: str = "B-01", exit_code: int = 2, **overrides: str) -> str:
    values = {
        "type": "storm_slab",
        "aspects": "S",
        "elevation_min_m": "2000",
        "elevation_max_m": "3000",
        "likelihood": "possible",
        "size": "1",
        "advice": "Careful.",
        **overrides,
    }
    return cli.error("forecast", "problem-add", code, *flags(**values), exit_code=exit_code)


def evidence_error(cli: Cli, observed: str, summary: str = "Field note") -> str:
    return cli.error(
        "forecast",
        "evidence-add",
        "B-01",
        *flags(kind="weather", summary=summary, observed_at=observed),
    )


def publish_error(cli: Cli, reviewer: str, code: str = "B-01") -> str:
    return cli.error("forecast", "publish", code, "--reviewer", reviewer)


def fill(cli: Cli, code: str = "B-01") -> None:
    rate(cli, code)
    add_problem(cli, code)
    add_evidence(cli, code)


def publish(cli: Cli, code: str = "B-01", reviewer: str = "M-02") -> dict[str, object]:
    cli.ok("forecast", "advance", code, "in_review")
    payload = cli.ok("forecast", "publish", code, "--reviewer", reviewer)
    assert isinstance(payload, dict)
    return payload


def published_bulletin(cli: Cli, code: str = "B-01", **overrides: str) -> dict[str, object]:
    draft(cli, code, **overrides)
    fill(cli, code)
    return publish(cli, code)


def adjacent_bulletin(cli: Cli) -> None:
    """Publish B-02 starting exactly when B-01 ends."""
    draft(cli, "B-02", valid_from="2027-01-11T06:00:00", valid_until="2027-01-12T06:00:00")
    rate(cli, "B-02", level=2)
    add_problem(cli, "B-02", type="storm_slab")
    add_evidence(cli, "B-02", observed="2027-01-10T10:00:00")
    publish(cli, "B-02")


def test_region_lifecycle_and_zone_link(cli: Cli) -> None:
    seed_zone(cli)
    region = cli.ok(
        "forecast", "region-add", "FR-01", *flags(name="North Alps", zone="T-01", notes="Drainage")
    )
    assert region["zone_code"] == "T-01"
    assert region["status"] == "active"
    assert (
        cli.error("forecast", "region-add", "FR-01", "--name", "Again") == "duplicate_region_code"
    )
    assert (
        cli.error("forecast", "region-add", "FR-02", *flags(name="South", zone="T-99"))
        == "zone_not_found"
    )
    cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    suspended = cli.ok("forecast", "region-status", "FR-02", "suspended")
    assert suspended["status"] == "suspended"
    assert cli.error("forecast", "region-status", "FR-02", "suspended", exit_code=2) == "no_changes"
    assert [r["code"] for r in cli.ok("forecast", "region-list", "--status", "active")] == ["FR-01"]
    assert [r["code"] for r in cli.ok("forecast", "region-list")] == ["FR-01", "FR-02"]
    assert cli.error("forecast", "region-status", "FR-99", "active") == "region_not_found"


def test_bulletin_draft_validation(cli: Cli) -> None:
    seed_forecast(cli)
    cli.ok("member", "add", "M-03", *flags(name="Retired", role="lead", status="inactive"))
    backwards = {"valid_until": "2027-01-10T06:00:00"}
    assert draft_error(cli, "B-01", exit_code=2, **backwards) == "bulletin_window_invalid"
    too_long = {"valid_until": "2027-01-13T06:00:01"}
    assert draft_error(cli, "B-01", exit_code=2, **too_long) == "bulletin_window_too_long"
    # Exactly 72 hours is the longest honest bulletin, and it passes.
    bulletin = draft(cli, valid_until="2027-01-13T06:00:00")
    assert bulletin["status"] == "draft"
    assert bulletin["overall_danger"] is None
    assert bulletin["danger_label"] is None
    assert bulletin["author_code"] == "M-01"
    assert draft_error(cli, "B-01") == "duplicate_bulletin_code"
    assert draft_error(cli, region="FR-99") == "region_not_found"
    assert draft_error(cli, author="M-99") == "member_not_found"
    assert draft_error(cli, author="M-03") == "author_not_active"


def test_bulletin_update_rules(cli: Cli) -> None:
    seed_forecast(cli)
    draft(cli)
    assert cli.error("forecast", "update", "B-01", exit_code=2) == "no_changes"
    updated = cli.ok("forecast", "update", "B-01", "--headline", "Danger easing by evening")
    assert updated["headline"] == "Danger easing by evening"
    assert updated["valid_from"] == WINDOW["valid_from"]
    add_evidence(cli, observed="2027-01-08T06:00:00")  # exactly 48h before the window
    # Moving the window a day later would strand that evidence.
    assert (
        cli.error(
            "forecast",
            "update",
            "B-01",
            *flags(valid_from="2027-01-11T06:00:00", valid_until="2027-01-12T06:00:00"),
        )
        == "evidence_outside_window"
    )
    moved = cli.ok("forecast", "update", "B-01", "--valid-until", "2027-01-11T18:00:00")
    assert moved["valid_until"] == "2027-01-11T18:00:00"
    assert (
        cli.error("forecast", "update", "B-01", "--valid-until", "2027-01-09T06:00:00", exit_code=2)
        == "bulletin_window_invalid"
    )
    assert cli.error("forecast", "update", "B-99", "--headline", "H") == "bulletin_not_found"


def test_advance_transitions(cli: Cli) -> None:
    seed_forecast(cli)
    draft(cli)
    assert cli.error("forecast", "advance", "B-01", "published") == "publish_requires_review"
    assert (
        cli.error("forecast", "advance", "B-01", "superseded") == "supersede_requires_replacement"
    )
    assert cli.error("forecast", "advance", "B-01", "expired") == "invalid_state_transition"
    assert cli.ok("forecast", "advance", "B-01", "in_review")["status"] == "in_review"
    # Review can send a bulletin back for rework, then withdraw it.
    assert cli.ok("forecast", "advance", "B-01", "draft")["status"] == "draft"
    cli.ok("forecast", "advance", "B-01", "in_review")
    assert cli.ok("forecast", "advance", "B-01", "withdrawn")["status"] == "withdrawn"
    assert cli.error("forecast", "advance", "B-01", "in_review") == "invalid_state_transition"
    draft(cli, "B-02")
    assert cli.ok("forecast", "advance", "B-02", "withdrawn")["status"] == "withdrawn"


def test_rating_upsert_and_overall_danger(cli: Cli) -> None:
    seed_forecast(cli)
    draft(cli)
    first = rate(cli, band="treeline", level=2)
    assert first["overall_danger"] == 2
    assert first["danger_label"] == "moderate"
    rate(cli, band="alpine", level=4)
    result = rate(cli, band="below_treeline", level=1)
    assert result["overall_danger"] == 4
    assert result["danger_label"] == "high"
    # Bands print top first regardless of entry order.
    assert [r["band"] for r in result["ratings"]] == ["alpine", "treeline", "below_treeline"]
    # Re-rating a band replaces it instead of stacking a second row.
    replaced = cli.ok(
        "forecast",
        "rating-set",
        "B-01",
        *flags(band="alpine", level="3", trend="falling", rationale="Settlement"),
    )
    assert replaced["overall_danger"] == 3
    assert len(replaced["ratings"]) == 3
    alpine = replaced["ratings"][0]
    assert (alpine["level"], alpine["trend"], alpine["label"]) == (3, "falling", "considerable")
    assert (
        cli.error("forecast", "rating-set", "B-01", *flags(band="alpine", level="6"), exit_code=2)
        == "out_of_range"
    )
    assert (
        cli.error("forecast", "rating-set", "B-01", *flags(band="alpine", level="0"), exit_code=2)
        == "out_of_range"
    )
    show = cli.ok("forecast", "show", "B-01")
    assert show["bands_rated"] == ["alpine", "treeline", "below_treeline"]
    assert show["rising_bands"] == ["treeline", "below_treeline"]


def test_problem_validation_and_removal(cli: Cli) -> None:
    seed_forecast(cli)
    draft(cli)
    added = add_problem(cli)
    problem = added["problem"]
    assert problem["aspects"] == "N,NE,E"  # canonical clockwise order
    assert problem["aspect_list"] == ["N", "NE", "E"]
    assert problem_error(cli, aspects="N,XX") == "invalid_aspects"
    assert problem_error(cli, aspects="N,N") == "duplicate_aspect"
    assert problem_error(cli, elevation_min_m="3000") == "elevation_range_invalid"
    assert problem_error(cli, size="6") == "out_of_range"
    removed = cli.ok("forecast", "problem-remove", "B-01", str(problem["id"]))
    assert removed["removed_problem_id"] == problem["id"]
    assert removed["problems"] == []
    assert (
        cli.error("forecast", "problem-remove", "B-01", str(problem["id"])) == "problem_not_found"
    )
    # A problem id from another bulletin is not removable through this one.
    draft(cli, "B-02")
    other = add_problem(cli, "B-02")["problem"]
    assert cli.error("forecast", "problem-remove", "B-01", str(other["id"])) == "problem_not_found"


def test_problem_cap_keeps_forecast_focused(cli: Cli) -> None:
    seed_forecast(cli)
    draft(cli)
    kinds = ["wind_slab", "storm_slab", "wet_snow", "loose_dry", "cornice"]
    for kind in kinds:
        add_problem(cli, type=kind)
    assert len(cli.ok("forecast", "show", "B-01")["problems"]) == 5
    glide = {"type": "glide", "elevation_min_m": "1800", "likelihood": "unlikely"}
    assert problem_error(cli, exit_code=1, size="3", **glide) == "too_many_problems"


def test_evidence_window_boundaries(cli: Cli) -> None:
    seed_forecast(cli)
    draft(cli)
    # 48 hours before valid_from is the oldest evidence that still counts.
    add_evidence(cli, observed="2027-01-08T06:00:00")
    assert evidence_error(cli, "2027-01-08T05:59:59", "Old storm") == "evidence_outside_window"
    # Observations inside the window, up to its end, are accepted.
    add_evidence(cli, observed="2027-01-11T06:00:00")
    assert evidence_error(cli, "2027-01-11T06:00:01", "Too late") == "evidence_outside_window"
    evidence = cli.ok("forecast", "show", "B-01")["evidence"]
    assert [entry["observed_at"] for entry in evidence] == [
        "2027-01-08T06:00:00",
        "2027-01-11T06:00:00",
    ]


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


def test_current_stale_and_public_summary(cli: Cli) -> None:
    seed_forecast(cli)
    code, payload, _ = cli.json("forecast", "current", "--region", "FR-01", "--at", AT)
    assert code == 1
    assert payload["stale"] is True
    assert payload["current"] is None
    assert payload["last_published"] is None
    code, public, _ = cli.json("forecast", "current", "--region", "FR-01", "--at", AT, "--public")
    assert code == 1
    assert public["headline"].startswith("No current avalanche bulletin for North Alps")
    published_bulletin(cli)
    rate_note = cli.ok("forecast", "show", "B-01")
    assert rate_note["ratings"][0]["trend"] == "rising"
    answer = cli.ok("forecast", "current", "--region", "FR-01", "--at", AT)
    assert answer["stale"] is False
    assert answer["current"]["code"] == "B-01"
    assert answer["current"]["problems"][0]["problem_type"] == "wind_slab"
    public = cli.ok("forecast", "current", "--region", "FR-01", "--at", AT, "--public")
    assert public["headline"] == (
        "North Alps: Considerable (3/5) avalanche danger until "
        "2027-01-11T06:00:00. Wind slab building on lee aspects"
    )
    assert public["bands"] == {"alpine": {"level": 3, "label": "considerable", "trend": "rising"}}
    assert public["travel_advice"] == ["Avoid lee slopes above 2200m."]
    assert public["rising_bands"] == ["alpine"]
    assert public["unrated_bands"] == ["treeline", "below_treeline"]
    assert public["evidence_count"] == 1
    assert (public["author"], public["reviewer"]) == ("M-01", "M-02")
    # The window includes its first moment and excludes its last.
    at_start = cli.ok("forecast", "current", "--region", "FR-01", "--at", "2027-01-10T06:00:00")
    assert at_start["current"]["code"] == "B-01"
    code, after, _ = cli.json(
        "forecast", "current", "--region", "FR-01", "--at", "2027-01-11T06:00:00"
    )
    assert code == 1
    assert after["last_published"]["code"] == "B-01"
    assert cli.error("forecast", "current", "--region", "FR-99") == "region_not_found"


def test_danger_matrix_and_stale_regions(cli: Cli) -> None:
    seed_forecast(cli)
    cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    cli.ok("forecast", "region-add", "FR-03", "--name", "Far East")
    cli.ok("forecast", "region-status", "FR-03", "suspended")
    published_bulletin(cli, "B-01")
    # B-01 rates only alpine; add the other bands through a second region.
    draft(cli, "B-02", region="FR-02")
    rate(cli, "B-02", band="alpine", level=2)
    rate(cli, "B-02", band="treeline", level=3)
    rate(cli, "B-02", band="below_treeline", level=2)
    add_problem(cli, "B-02", type="storm_slab")
    add_evidence(cli, "B-02")
    publish(cli, "B-02")
    matrix = cli.ok("forecast", "matrix", "--at", AT)
    rows = {row["region"]: row for row in matrix["regions"]}
    assert rows["FR-01"]["bands"] == {"alpine": 3, "treeline": None, "below_treeline": None}
    assert rows["FR-02"]["bands"] == {"alpine": 2, "treeline": 3, "below_treeline": 2}
    assert rows["FR-02"]["overall_danger"] == 3
    assert rows["FR-01"]["rising_bands"] == ["alpine"]
    assert rows["FR-01"]["next_scheduled"] is None
    assert rows["FR-03"]["stale"] is True
    assert rows["FR-03"]["bulletin"] is None
    # Suspended regions are gaps in the matrix but not stale alarms.
    assert matrix["stale_active_regions"] == []
    code, stale, _ = cli.json("forecast", "stale", "--at", AT)
    assert code == 0
    assert stale["stale_regions"] == [] and stale["count"] == 0
    coverage = {row["region"]: row for row in stale["coverage"]}
    assert coverage["FR-01"]["covered_until"] == "2027-01-11T06:00:00"
    assert coverage["FR-01"]["uncovered_hours_next_72"] == 54.0
    assert coverage["FR-02"]["next_published_from"] is None
    later = "2027-01-12T12:00:00"
    code, stale, _ = cli.json("forecast", "stale", "--at", later)
    assert code == 1
    assert [row["region"] for row in stale["stale_regions"]] == ["FR-01", "FR-02"]
    assert stale["stale_regions"][0]["last_published"]["valid_until"] == "2027-01-11T06:00:00"
    matrix = cli.ok("forecast", "matrix", "--at", later)
    assert matrix["stale_active_regions"] == ["FR-01", "FR-02"]


def test_problem_summary_across_regions(cli: Cli) -> None:
    seed_forecast(cli)
    cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    published_bulletin(cli, "B-01")
    draft(cli, "B-02", region="FR-02")
    rate(cli, "B-02", level=2)
    add_problem(cli, "B-02", size="3")
    add_problem(
        cli,
        "B-02",
        type="wet_snow",
        aspects="S,SW",
        likelihood="possible",
        elevation_min_m="1500",
        elevation_max_m="2200",
        advice="Be off sunlit slopes by midday.",
    )
    add_evidence(cli, "B-02")
    publish(cli, "B-02")
    summary = cli.ok("forecast", "problem-summary", "--at", AT)
    assert summary["live_bulletins"] == 2
    assert summary["regions_covered"] == 2
    assert summary["total_problems"] == 3
    assert summary["by_type"]["wind_slab"] == {
        "count": 2,
        "regions": 2,
        "max_destructive_size": 3,
    }
    assert summary["by_type"]["wet_snow"]["count"] == 1
    assert summary["by_likelihood"] == {"likely": 2, "possible": 1}
    assert summary["by_aspect"] == {"N": 2, "NE": 2, "E": 2, "S": 1, "SW": 1}
    assert summary["elevation_span_m"] == {"min_m": 1500, "max_m": 3200}
    empty = cli.ok("forecast", "problem-summary", "--at", "2027-02-01T00:00:00")
    assert empty["live_bulletins"] == 0
    assert empty["by_type"] == {}


def test_bulletin_list_history_and_filters(cli: Cli) -> None:
    seed_forecast(cli)
    cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    published_bulletin(cli, "B-01")
    draft(cli, "B-02", valid_from="2027-01-11T06:00:00", valid_until="2027-01-12T06:00:00")
    draft(cli, "B-03", region="FR-02")
    history = cli.ok("forecast", "list", "--region", "FR-01")
    assert [row["code"] for row in history] == ["B-02", "B-01"]  # newest window first
    assert history[1]["overall_danger"] == 3
    assert history[1]["danger_label"] == "considerable"
    assert history[0]["overall_danger"] is None
    drafts = cli.ok("forecast", "list", "--status", "draft")
    assert sorted(row["code"] for row in drafts) == ["B-02", "B-03"]
    assert cli.error("forecast", "list", "--region", "FR-99") == "region_not_found"
    assert cli.error("forecast", "show", "B-99") == "bulletin_not_found"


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


def test_forecast_audit_trail(cli: Cli) -> None:
    seed_forecast(cli)
    published_bulletin(cli)
    entries = cli.ok("audit", "list", "--entity", "forecast_bulletin")
    actions = [entry["action"] for entry in entries]
    assert actions == [
        "publish",
        "status",
        "evidence_add",
        "problem_add",
        "rating",
        "create",
    ]
    publish_entry = entries[0]
    assert publish_entry["detail"]["reviewer"] == "M-02"
    assert publish_entry["detail"]["overall_danger"] == 3
    region_entries = cli.ok("audit", "list", "--entity", "forecast_region")
    assert [entry["action"] for entry in region_entries] == ["create"]


def test_forecast_text_output(cli: Cli) -> None:
    seed_forecast(cli)
    published_bulletin(cli)
    code, out, _ = cli.run("forecast", "list")
    assert code == 0
    assert "B-01" in out
    assert "considerable" in out
    code, out, _ = cli.run("forecast", "current", "--region", "FR-01", "--at", AT, "--public")
    assert code == 0
    assert "Considerable (3/5)" in out
    code, out, _ = cli.run("forecast", "stale", "--at", "2027-01-12T12:00:00")
    assert code == 1
    assert "FR-01" in out


def test_clone_carries_content_but_not_evidence(cli: Cli) -> None:
    seed_forecast(cli)
    published_bulletin(cli, "B-01")
    cloned = cli.ok(
        "forecast",
        "add",
        "B-02",
        *flags(
            region="FR-01",
            author="M-02",
            valid_from="2027-01-11T06:00:00",
            valid_until="2027-01-12T06:00:00",
            **{"from": "B-01"},
        ),
    )
    assert cloned["cloned_from"] == "B-01"
    assert cloned["cloned_ratings"] == 1
    assert cloned["cloned_problems"] == 1
    assert cloned["headline"] == "Wind slab building on lee aspects"
    assert cloned["status"] == "draft"
    show = cli.ok("forecast", "show", "B-02")
    assert show["evidence"] == []
    assert show["overall_danger"] == 3
    # Fresh evidence is still required before the clone can publish.
    cli.ok("forecast", "advance", "B-02", "in_review")
    assert publish_error(cli, "M-01", code="B-02") == "evidence_required"
    add_evidence(cli, "B-02", observed="2027-01-10T20:00:00")
    assert cli.ok("forecast", "publish", "B-02", "--reviewer", "M-01")["status"] == "published"


def test_clone_refusals_and_missing_headline(cli: Cli) -> None:
    seed_forecast(cli)
    cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    draft(cli, "B-01")
    assert draft_error(cli, "B-02", region="FR-02", **{"from": "B-01"}) == "clone_region_mismatch"
    assert draft_error(cli, "B-02", **{"from": "B-99"}) == "bulletin_not_found"
    # Without a clone source, headline and summary are still required.
    values = {"region": "FR-01", "author": "M-01", **WINDOW}
    assert cli.error("forecast", "add", "B-02", *flags(**values), exit_code=2) == "missing_field"
    plain = draft(cli, "B-02")
    assert plain["cloned_from"] is None
    assert plain["cloned_ratings"] == 0
    assert plain["cloned_problems"] == 0


def test_author_reassignment_on_update(cli: Cli) -> None:
    seed_forecast(cli)
    draft(cli)
    fill(cli)
    updated = cli.ok("forecast", "update", "B-01", "--author", "M-02")
    assert updated["author_code"] == "M-02"
    # The outgoing author may now review, since authorship moved.
    published = publish(cli, reviewer="M-01")
    assert published["reviewer_code"] == "M-01"
    draft(cli, "B-02")
    assert cli.error("forecast", "update", "B-02", "--author", "M-99") == "member_not_found"


def test_coverage_merges_adjacent_bulletins(cli: Cli) -> None:
    seed_forecast(cli)
    code, stale, _ = cli.json("forecast", "stale", "--at", AT)
    assert code == 1
    assert stale["coverage"] == [
        {
            "region": "FR-01",
            "covered_until": None,
            "uncovered_hours_next_72": 72.0,
            "next_published_from": None,
        }
    ]
    published_bulletin(cli, "B-01")
    adjacent_bulletin(cli)
    stale = cli.ok("forecast", "stale", "--at", AT)
    coverage = stale["coverage"][0]
    # Adjacent windows read as one continuous cover to Jan 12 06:00.
    assert coverage["covered_until"] == "2027-01-12T06:00:00"
    assert coverage["uncovered_hours_next_72"] == 30.0
    assert coverage["next_published_from"] == "2027-01-11T06:00:00"


def test_bulletin_diff_for_handover(cli: Cli) -> None:
    seed_forecast(cli)
    published_bulletin(cli, "B-01")
    draft(
        cli,
        "B-02",
        author="M-02",
        valid_from="2027-01-10T18:00:00",
        valid_until="2027-01-11T18:00:00",
        headline="Danger rising faster than expected",
    )
    rate(cli, "B-02", level=4)
    cli.ok(
        "forecast",
        "rating-set",
        "B-02",
        *flags(band="treeline", level="3", trend="steady"),
    )
    add_problem(cli, "B-02", type="persistent_slab", aspects="N,NE", size="3")
    add_evidence(cli, "B-02", observed="2027-01-10T16:00:00")
    diff = cli.ok("forecast", "diff", "B-01", "B-02")
    assert diff["same_region"] is True
    assert (diff["overall_from"], diff["overall_to"], diff["overall_delta"]) == (3, 4, 1)
    assert diff["band_changes"]["alpine"] == {
        "from_level": 3,
        "to_level": 4,
        "from_trend": "rising",
        "to_trend": "rising",
    }
    assert diff["band_changes"]["treeline"]["from_level"] is None
    assert diff["problems_added"] == ["persistent_slab"]
    assert diff["problems_removed"] == ["wind_slab"]
    assert diff["headline_changed"] is True
    assert diff["summary_changed"] is False
    assert diff["window_shift_hours"] == 12.0
    assert (diff["author_from"], diff["author_to"]) == ("M-01", "M-02")
    assert cli.error("forecast", "diff", "B-01", "B-99") == "bulletin_not_found"


def test_detail_derivations(cli: Cli) -> None:
    seed_forecast(cli)
    draft(cli)
    rate(cli, band="alpine", level=3)
    cli.ok(
        "forecast",
        "rating-set",
        "B-01",
        *flags(band="treeline", level="2", trend="falling"),
    )
    add_problem(cli, size="3")
    add_problem(
        cli,
        type="wet_snow",
        aspects="S,SW",
        elevation_min_m="1500",
        elevation_max_m="2200",
        likelihood="possible",
        advice="Be off sunlit slopes by midday.",
    )
    add_evidence(cli)
    cli.ok(
        "forecast",
        "evidence-add",
        "B-01",
        *flags(
            kind="weather",
            summary="40cm new snow, moderate wind",
            observed_at="2027-01-10T05:00:00",
            source="summit station",
        ),
    )
    show = cli.ok("forecast", "show", "B-01")
    assert show["unrated_bands"] == ["below_treeline"]
    assert show["falling_bands"] == ["treeline"]
    assert show["aspects_covered"] == ["N", "NE", "E", "S", "SW"]
    assert show["max_destructive_size"] == 3
    assert show["evidence_by_kind"] == {"snowpack": 1, "weather": 1}
    assert show["newest_evidence_at"] == "2027-01-10T05:00:00"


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


def test_current_reports_coverage_and_next_scheduled(cli: Cli) -> None:
    seed_forecast(cli)
    published_bulletin(cli, "B-01")
    draft(cli, "B-02", valid_from="2027-01-11T06:00:00", valid_until="2027-01-12T06:00:00")
    answer = cli.ok("forecast", "current", "--region", "FR-01", "--at", AT)
    assert answer["coverage"]["covered_until"] == "2027-01-11T06:00:00"
    assert answer["next_scheduled"] == {
        "code": "B-02",
        "status": "draft",
        "valid_from": "2027-01-11T06:00:00",
    }
    matrix = cli.ok("forecast", "matrix", "--at", AT)
    assert matrix["regions"][0]["next_scheduled"]["code"] == "B-02"
    # Once the draft is withdrawn it no longer counts as scheduled cover.
    cli.ok("forecast", "advance", "B-02", "withdrawn")
    answer = cli.ok("forecast", "current", "--region", "FR-01", "--at", AT)
    assert answer["next_scheduled"] is None
