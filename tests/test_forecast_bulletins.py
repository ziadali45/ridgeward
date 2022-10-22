"""Avalanche forecast bulletins: regions, drafting, content, and cloning.

Also home to the shared forecast seed helpers imported by the
publication and reports test modules.
"""

from __future__ import annotations

from conftest import Cli, flags, seed_member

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


def test_region_lifecycle_and_zone_link(zone_cli: Cli) -> None:
    region = zone_cli.ok(
        "forecast", "region-add", "FR-01", *flags(name="North Alps", zone="T-01", notes="Drainage")
    )
    assert region["zone_code"] == "T-01"
    assert region["status"] == "active"
    assert (
        zone_cli.error("forecast", "region-add", "FR-01", "--name", "Again")
        == "duplicate_region_code"
    )
    assert (
        zone_cli.error("forecast", "region-add", "FR-02", *flags(name="South", zone="T-99"))
        == "zone_not_found"
    )
    zone_cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    suspended = zone_cli.ok("forecast", "region-status", "FR-02", "suspended")
    assert suspended["status"] == "suspended"
    assert (
        zone_cli.error("forecast", "region-status", "FR-02", "suspended", exit_code=2)
        == "no_changes"
    )
    assert [r["code"] for r in zone_cli.ok("forecast", "region-list", "--status", "active")] == [
        "FR-01"
    ]
    assert [r["code"] for r in zone_cli.ok("forecast", "region-list")] == ["FR-01", "FR-02"]
    assert zone_cli.error("forecast", "region-status", "FR-99", "active") == "region_not_found"


def test_bulletin_draft_validation(forecast_cli: Cli) -> None:
    forecast_cli.ok("member", "add", "M-03", *flags(name="Retired", role="lead", status="inactive"))
    backwards = {"valid_until": "2027-01-10T06:00:00"}
    assert draft_error(forecast_cli, "B-01", exit_code=2, **backwards) == "bulletin_window_invalid"
    too_long = {"valid_until": "2027-01-13T06:00:01"}
    assert draft_error(forecast_cli, "B-01", exit_code=2, **too_long) == "bulletin_window_too_long"
    # Exactly 72 hours is the longest honest bulletin, and it passes.
    bulletin = draft(forecast_cli, valid_until="2027-01-13T06:00:00")
    assert bulletin["status"] == "draft"
    assert bulletin["overall_danger"] is None
    assert bulletin["danger_label"] is None
    assert bulletin["author_code"] == "M-01"
    assert draft_error(forecast_cli, "B-01") == "duplicate_bulletin_code"
    assert draft_error(forecast_cli, region="FR-99") == "region_not_found"
    assert draft_error(forecast_cli, author="M-99") == "member_not_found"
    assert draft_error(forecast_cli, author="M-03") == "author_not_active"


def test_bulletin_update_rules(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    assert forecast_cli.error("forecast", "update", "B-01", exit_code=2) == "no_changes"
    updated = forecast_cli.ok(
        "forecast", "update", "B-01", "--headline", "Danger easing by evening"
    )
    assert updated["headline"] == "Danger easing by evening"
    assert updated["valid_from"] == WINDOW["valid_from"]
    add_evidence(forecast_cli, observed="2027-01-08T06:00:00")  # exactly 48h before the window
    # Moving the window a day later would strand that evidence.
    assert (
        forecast_cli.error(
            "forecast",
            "update",
            "B-01",
            *flags(valid_from="2027-01-11T06:00:00", valid_until="2027-01-12T06:00:00"),
        )
        == "evidence_outside_window"
    )
    moved = forecast_cli.ok("forecast", "update", "B-01", "--valid-until", "2027-01-11T18:00:00")
    assert moved["valid_until"] == "2027-01-11T18:00:00"
    assert (
        forecast_cli.error(
            "forecast", "update", "B-01", "--valid-until", "2027-01-09T06:00:00", exit_code=2
        )
        == "bulletin_window_invalid"
    )
    assert (
        forecast_cli.error("forecast", "update", "B-99", "--headline", "H") == "bulletin_not_found"
    )


def test_advance_transitions(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    assert (
        forecast_cli.error("forecast", "advance", "B-01", "published") == "publish_requires_review"
    )
    assert (
        forecast_cli.error("forecast", "advance", "B-01", "superseded")
        == "supersede_requires_replacement"
    )
    assert (
        forecast_cli.error("forecast", "advance", "B-01", "expired") == "invalid_state_transition"
    )
    assert forecast_cli.ok("forecast", "advance", "B-01", "in_review")["status"] == "in_review"
    # Review can send a bulletin back for rework, then withdraw it.
    assert forecast_cli.ok("forecast", "advance", "B-01", "draft")["status"] == "draft"
    forecast_cli.ok("forecast", "advance", "B-01", "in_review")
    assert forecast_cli.ok("forecast", "advance", "B-01", "withdrawn")["status"] == "withdrawn"
    assert (
        forecast_cli.error("forecast", "advance", "B-01", "in_review") == "invalid_state_transition"
    )
    draft(forecast_cli, "B-02")
    assert forecast_cli.ok("forecast", "advance", "B-02", "withdrawn")["status"] == "withdrawn"


def test_rating_upsert_and_overall_danger(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    first = rate(forecast_cli, band="treeline", level=2)
    assert first["overall_danger"] == 2
    assert first["danger_label"] == "moderate"
    rate(forecast_cli, band="alpine", level=4)
    result = rate(forecast_cli, band="below_treeline", level=1)
    assert result["overall_danger"] == 4
    assert result["danger_label"] == "high"
    # Bands print top first regardless of entry order.
    assert [r["band"] for r in result["ratings"]] == ["alpine", "treeline", "below_treeline"]
    # Re-rating a band replaces it instead of stacking a second row.
    replaced = forecast_cli.ok(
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
        forecast_cli.error(
            "forecast", "rating-set", "B-01", *flags(band="alpine", level="6"), exit_code=2
        )
        == "out_of_range"
    )
    assert (
        forecast_cli.error(
            "forecast", "rating-set", "B-01", *flags(band="alpine", level="0"), exit_code=2
        )
        == "out_of_range"
    )
    show = forecast_cli.ok("forecast", "show", "B-01")
    assert show["bands_rated"] == ["alpine", "treeline", "below_treeline"]
    assert show["rising_bands"] == ["treeline", "below_treeline"]


def test_problem_validation_and_removal(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    added = add_problem(forecast_cli)
    problem = added["problem"]
    assert problem["aspects"] == "N,NE,E"  # canonical clockwise order
    assert problem["aspect_list"] == ["N", "NE", "E"]
    assert problem_error(forecast_cli, aspects="N,XX") == "invalid_aspects"
    assert problem_error(forecast_cli, aspects="N,N") == "duplicate_aspect"
    assert problem_error(forecast_cli, elevation_min_m="3000") == "elevation_range_invalid"
    assert problem_error(forecast_cli, size="6") == "out_of_range"
    removed = forecast_cli.ok("forecast", "problem-remove", "B-01", str(problem["id"]))
    assert removed["removed_problem_id"] == problem["id"]
    assert removed["problems"] == []
    assert (
        forecast_cli.error("forecast", "problem-remove", "B-01", str(problem["id"]))
        == "problem_not_found"
    )
    # A problem id from another bulletin is not removable through this one.
    draft(forecast_cli, "B-02")
    other = add_problem(forecast_cli, "B-02")["problem"]
    assert (
        forecast_cli.error("forecast", "problem-remove", "B-01", str(other["id"]))
        == "problem_not_found"
    )


def test_problem_cap_keeps_forecast_focused(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    kinds = ["wind_slab", "storm_slab", "wet_snow", "loose_dry", "cornice"]
    for kind in kinds:
        add_problem(forecast_cli, type=kind)
    assert len(forecast_cli.ok("forecast", "show", "B-01")["problems"]) == 5
    glide = {"type": "glide", "elevation_min_m": "1800", "likelihood": "unlikely"}
    assert problem_error(forecast_cli, exit_code=1, size="3", **glide) == "too_many_problems"


def test_evidence_window_boundaries(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    # 48 hours before valid_from is the oldest evidence that still counts.
    add_evidence(forecast_cli, observed="2027-01-08T06:00:00")
    assert (
        evidence_error(forecast_cli, "2027-01-08T05:59:59", "Old storm")
        == "evidence_outside_window"
    )
    # Observations inside the window, up to its end, are accepted.
    add_evidence(forecast_cli, observed="2027-01-11T06:00:00")
    assert (
        evidence_error(forecast_cli, "2027-01-11T06:00:01", "Too late") == "evidence_outside_window"
    )
    evidence = forecast_cli.ok("forecast", "show", "B-01")["evidence"]
    assert [entry["observed_at"] for entry in evidence] == [
        "2027-01-08T06:00:00",
        "2027-01-11T06:00:00",
    ]


def test_clone_carries_content_but_not_evidence(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli, "B-01")
    cloned = forecast_cli.ok(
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
    show = forecast_cli.ok("forecast", "show", "B-02")
    assert show["evidence"] == []
    assert show["overall_danger"] == 3
    # Fresh evidence is still required before the clone can publish.
    forecast_cli.ok("forecast", "advance", "B-02", "in_review")
    assert publish_error(forecast_cli, "M-01", code="B-02") == "evidence_required"
    add_evidence(forecast_cli, "B-02", observed="2027-01-10T20:00:00")
    assert (
        forecast_cli.ok("forecast", "publish", "B-02", "--reviewer", "M-01")["status"]
        == "published"
    )


def test_clone_refusals_and_missing_headline(forecast_cli: Cli) -> None:
    forecast_cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    draft(forecast_cli, "B-01")
    assert (
        draft_error(forecast_cli, "B-02", region="FR-02", **{"from": "B-01"})
        == "clone_region_mismatch"
    )
    assert draft_error(forecast_cli, "B-02", **{"from": "B-99"}) == "bulletin_not_found"
    # Without a clone source, headline and summary are still required.
    values = {"region": "FR-01", "author": "M-01", **WINDOW}
    assert (
        forecast_cli.error("forecast", "add", "B-02", *flags(**values), exit_code=2)
        == "missing_field"
    )
    plain = draft(forecast_cli, "B-02")
    assert plain["cloned_from"] is None
    assert plain["cloned_ratings"] == 0
    assert plain["cloned_problems"] == 0


def test_author_reassignment_on_update(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    fill(forecast_cli)
    updated = forecast_cli.ok("forecast", "update", "B-01", "--author", "M-02")
    assert updated["author_code"] == "M-02"
    # The outgoing author may now review, since authorship moved.
    published = publish(forecast_cli, reviewer="M-01")
    assert published["reviewer_code"] == "M-01"
    draft(forecast_cli, "B-02")
    assert (
        forecast_cli.error("forecast", "update", "B-02", "--author", "M-99") == "member_not_found"
    )
