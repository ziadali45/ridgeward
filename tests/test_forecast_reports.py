"""Avalanche forecast reports: current, matrix, coverage, and handover."""

from __future__ import annotations

from conftest import Cli, flags
from test_forecast_bulletins import (
    AT,
    add_evidence,
    add_problem,
    adjacent_bulletin,
    draft,
    publish,
    published_bulletin,
    rate,
)


def test_current_stale_and_public_summary(forecast_cli: Cli) -> None:
    code, payload, _ = forecast_cli.json("forecast", "current", "--region", "FR-01", "--at", AT)
    assert code == 1
    assert payload["stale"] is True
    assert payload["current"] is None
    assert payload["last_published"] is None
    code, public, _ = forecast_cli.json(
        "forecast", "current", "--region", "FR-01", "--at", AT, "--public"
    )
    assert code == 1
    assert public["headline"].startswith("No current avalanche bulletin for North Alps")
    published_bulletin(forecast_cli)
    rate_note = forecast_cli.ok("forecast", "show", "B-01")
    assert rate_note["ratings"][0]["trend"] == "rising"
    answer = forecast_cli.ok("forecast", "current", "--region", "FR-01", "--at", AT)
    assert answer["stale"] is False
    assert answer["current"]["code"] == "B-01"
    assert answer["current"]["problems"][0]["problem_type"] == "wind_slab"
    public = forecast_cli.ok("forecast", "current", "--region", "FR-01", "--at", AT, "--public")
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
    at_start = forecast_cli.ok(
        "forecast", "current", "--region", "FR-01", "--at", "2027-01-10T06:00:00"
    )
    assert at_start["current"]["code"] == "B-01"
    code, after, _ = forecast_cli.json(
        "forecast", "current", "--region", "FR-01", "--at", "2027-01-11T06:00:00"
    )
    assert code == 1
    assert after["last_published"]["code"] == "B-01"
    assert forecast_cli.error("forecast", "current", "--region", "FR-99") == "region_not_found"


def test_danger_matrix_and_stale_regions(forecast_cli: Cli) -> None:
    forecast_cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    forecast_cli.ok("forecast", "region-add", "FR-03", "--name", "Far East")
    forecast_cli.ok("forecast", "region-status", "FR-03", "suspended")
    published_bulletin(forecast_cli, "B-01")
    # B-01 rates only alpine; add the other bands through a second region.
    draft(forecast_cli, "B-02", region="FR-02")
    rate(forecast_cli, "B-02", band="alpine", level=2)
    rate(forecast_cli, "B-02", band="treeline", level=3)
    rate(forecast_cli, "B-02", band="below_treeline", level=2)
    add_problem(forecast_cli, "B-02", type="storm_slab")
    add_evidence(forecast_cli, "B-02")
    publish(forecast_cli, "B-02")
    matrix = forecast_cli.ok("forecast", "matrix", "--at", AT)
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
    code, stale, _ = forecast_cli.json("forecast", "stale", "--at", AT)
    assert code == 0
    assert stale["stale_regions"] == [] and stale["count"] == 0
    coverage = {row["region"]: row for row in stale["coverage"]}
    assert coverage["FR-01"]["covered_until"] == "2027-01-11T06:00:00"
    assert coverage["FR-01"]["uncovered_hours_next_72"] == 54.0
    assert coverage["FR-02"]["next_published_from"] is None
    later = "2027-01-12T12:00:00"
    code, stale, _ = forecast_cli.json("forecast", "stale", "--at", later)
    assert code == 1
    assert [row["region"] for row in stale["stale_regions"]] == ["FR-01", "FR-02"]
    assert stale["stale_regions"][0]["last_published"]["valid_until"] == "2027-01-11T06:00:00"
    matrix = forecast_cli.ok("forecast", "matrix", "--at", later)
    assert matrix["stale_active_regions"] == ["FR-01", "FR-02"]


def test_problem_summary_across_regions(forecast_cli: Cli) -> None:
    forecast_cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    published_bulletin(forecast_cli, "B-01")
    draft(forecast_cli, "B-02", region="FR-02")
    rate(forecast_cli, "B-02", level=2)
    add_problem(forecast_cli, "B-02", size="3")
    add_problem(
        forecast_cli,
        "B-02",
        type="wet_snow",
        aspects="S,SW",
        likelihood="possible",
        elevation_min_m="1500",
        elevation_max_m="2200",
        advice="Be off sunlit slopes by midday.",
    )
    add_evidence(forecast_cli, "B-02")
    publish(forecast_cli, "B-02")
    summary = forecast_cli.ok("forecast", "problem-summary", "--at", AT)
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
    empty = forecast_cli.ok("forecast", "problem-summary", "--at", "2027-02-01T00:00:00")
    assert empty["live_bulletins"] == 0
    assert empty["by_type"] == {}


def test_bulletin_list_history_and_filters(forecast_cli: Cli) -> None:
    forecast_cli.ok("forecast", "region-add", "FR-02", "--name", "South Bowls")
    published_bulletin(forecast_cli, "B-01")
    draft(forecast_cli, "B-02", valid_from="2027-01-11T06:00:00", valid_until="2027-01-12T06:00:00")
    draft(forecast_cli, "B-03", region="FR-02")
    history = forecast_cli.ok("forecast", "list", "--region", "FR-01")
    assert [row["code"] for row in history] == ["B-02", "B-01"]  # newest window first
    assert history[1]["overall_danger"] == 3
    assert history[1]["danger_label"] == "considerable"
    assert history[0]["overall_danger"] is None
    drafts = forecast_cli.ok("forecast", "list", "--status", "draft")
    assert sorted(row["code"] for row in drafts) == ["B-02", "B-03"]
    assert forecast_cli.error("forecast", "list", "--region", "FR-99") == "region_not_found"
    assert forecast_cli.error("forecast", "show", "B-99") == "bulletin_not_found"


def test_forecast_audit_trail(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli)
    entries = forecast_cli.ok("audit", "list", "--entity", "forecast_bulletin")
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
    region_entries = forecast_cli.ok("audit", "list", "--entity", "forecast_region")
    assert [entry["action"] for entry in region_entries] == ["create"]


def test_forecast_text_output(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli)
    code, out, _ = forecast_cli.run("forecast", "list")
    assert code == 0
    assert "B-01" in out
    assert "considerable" in out
    code, out, _ = forecast_cli.run(
        "forecast", "current", "--region", "FR-01", "--at", AT, "--public"
    )
    assert code == 0
    assert "Considerable (3/5)" in out
    code, out, _ = forecast_cli.run("forecast", "stale", "--at", "2027-01-12T12:00:00")
    assert code == 1
    assert "FR-01" in out


def test_coverage_merges_adjacent_bulletins(forecast_cli: Cli) -> None:
    code, stale, _ = forecast_cli.json("forecast", "stale", "--at", AT)
    assert code == 1
    assert stale["coverage"] == [
        {
            "region": "FR-01",
            "covered_until": None,
            "uncovered_hours_next_72": 72.0,
            "next_published_from": None,
        }
    ]
    published_bulletin(forecast_cli, "B-01")
    adjacent_bulletin(forecast_cli)
    stale = forecast_cli.ok("forecast", "stale", "--at", AT)
    coverage = stale["coverage"][0]
    # Adjacent windows read as one continuous cover to Jan 12 06:00.
    assert coverage["covered_until"] == "2027-01-12T06:00:00"
    assert coverage["uncovered_hours_next_72"] == 30.0
    assert coverage["next_published_from"] == "2027-01-11T06:00:00"


def test_bulletin_diff_for_handover(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli, "B-01")
    draft(
        forecast_cli,
        "B-02",
        author="M-02",
        valid_from="2027-01-10T18:00:00",
        valid_until="2027-01-11T18:00:00",
        headline="Danger rising faster than expected",
    )
    rate(forecast_cli, "B-02", level=4)
    forecast_cli.ok(
        "forecast",
        "rating-set",
        "B-02",
        *flags(band="treeline", level="3", trend="steady"),
    )
    add_problem(forecast_cli, "B-02", type="persistent_slab", aspects="N,NE", size="3")
    add_evidence(forecast_cli, "B-02", observed="2027-01-10T16:00:00")
    diff = forecast_cli.ok("forecast", "diff", "B-01", "B-02")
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
    assert forecast_cli.error("forecast", "diff", "B-01", "B-99") == "bulletin_not_found"


def test_detail_derivations(forecast_cli: Cli) -> None:
    draft(forecast_cli)
    rate(forecast_cli, band="alpine", level=3)
    forecast_cli.ok(
        "forecast",
        "rating-set",
        "B-01",
        *flags(band="treeline", level="2", trend="falling"),
    )
    add_problem(forecast_cli, size="3")
    add_problem(
        forecast_cli,
        type="wet_snow",
        aspects="S,SW",
        elevation_min_m="1500",
        elevation_max_m="2200",
        likelihood="possible",
        advice="Be off sunlit slopes by midday.",
    )
    add_evidence(forecast_cli)
    forecast_cli.ok(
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
    show = forecast_cli.ok("forecast", "show", "B-01")
    assert show["unrated_bands"] == ["below_treeline"]
    assert show["falling_bands"] == ["treeline"]
    assert show["aspects_covered"] == ["N", "NE", "E", "S", "SW"]
    assert show["max_destructive_size"] == 3
    assert show["evidence_by_kind"] == {"snowpack": 1, "weather": 1}
    assert show["newest_evidence_at"] == "2027-01-10T05:00:00"


def test_current_reports_coverage_and_next_scheduled(forecast_cli: Cli) -> None:
    published_bulletin(forecast_cli, "B-01")
    draft(forecast_cli, "B-02", valid_from="2027-01-11T06:00:00", valid_until="2027-01-12T06:00:00")
    answer = forecast_cli.ok("forecast", "current", "--region", "FR-01", "--at", AT)
    assert answer["coverage"]["covered_until"] == "2027-01-11T06:00:00"
    assert answer["next_scheduled"] == {
        "code": "B-02",
        "status": "draft",
        "valid_from": "2027-01-11T06:00:00",
    }
    matrix = forecast_cli.ok("forecast", "matrix", "--at", AT)
    assert matrix["regions"][0]["next_scheduled"]["code"] == "B-02"
    # Once the draft is withdrawn it no longer counts as scheduled cover.
    forecast_cli.ok("forecast", "advance", "B-02", "withdrawn")
    answer = forecast_cli.ok("forecast", "current", "--region", "FR-01", "--at", AT)
    assert answer["next_scheduled"] is None
