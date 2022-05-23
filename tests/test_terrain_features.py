"""Terrain-park features, inspections, and maintenance closures."""

from __future__ import annotations

from conftest import Cli, answer, flags, seed_feature, seed_terrain_base


def _inspect(cli: Cli, result: str, at: str, **extra: str) -> object:
    values: dict[str, str | bool | None] = {
        "feature": "FEA-01",
        "member": "M-01",
        "result": result,
        "inspected_at": at,
    }
    values.update(extra)
    return cli.ok("terrain", "inspection-record", *flags(**values))


def _closure(cli: Cli, code: str, starts: str, ends: str) -> object:
    return cli.ok(
        "terrain",
        "closure-add",
        code,
        *flags(feature="FEA-01", starts_on=starts, ends_on=ends, reason="Reshape lip"),
    )


def test_feature_create_requires_terrain_park_zone(cli: Cli) -> None:
    seed_terrain_base(cli)
    feature = seed_feature(cli, difficulty="large")
    assert feature["zone_code"] == "TP-01"
    assert feature["status"] == "open"
    assert feature["difficulty"] == "large"
    assert feature["inspection_interval_days"] == 1
    assert feature["next_inspection_due_on"] == "2026-01-02"
    assert feature["open_closures"] == 0
    assert (
        cli.error(
            "terrain",
            "feature-add",
            "FEA-09",
            *flags(zone="T-01", name="Trail jump", kind="jump", size_m="5"),
            exit_code=2,
        )
        == "zone_not_terrain_park"
    )
    assert (
        cli.error(
            "terrain",
            "feature-add",
            "FEA-01",
            *flags(zone="TP-01", name="Dupe", kind="rail", size_m="5"),
        )
        == "duplicate_feature_code"
    )
    rail = seed_feature(cli, "FEA-02", kind="rail", size_m="6")
    assert rail["inspection_interval_days"] == 7
    assert rail["next_inspection_due_on"] == "2026-01-08"
    rows = cli.ok("terrain", "feature-list", "--kind", "rail")
    assert [row["code"] for row in rows] == ["FEA-02"]
    shown = cli.ok("terrain", "feature-show", "FEA-01", "--as-of", "2026-01-01")
    assert shown["inspections"] == []
    assert shown["closures"] == []
    assert cli.error("terrain", "feature-show", "FEA-99") == "feature_not_found"


def test_failed_inspection_closes_and_pass_reopens(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_feature(cli)
    failed = _inspect(cli, "fail", "2026-01-03T08:00", landing_condition="rutted")
    assert failed["feature_status"] == "closed"
    assert failed["landing_condition"] == "rutted"
    assert failed["blocked_by_closure"] is False
    # The manual flip cannot override the failed inspection.
    assert cli.error("terrain", "feature-status", "FEA-01", "open") == "feature_inspection_failed"
    passed = _inspect(cli, "pass", "2026-01-04T08:00", landing_condition="good")
    assert passed["feature_status"] == "open"
    feature = cli.ok("terrain", "feature-show", "FEA-01", "--as-of", "2026-01-04")
    assert feature["status"] == "open"
    assert feature["last_inspected_on"] == "2026-01-04"
    assert feature["next_inspection_due_on"] == "2026-01-05"
    history = cli.ok("terrain", "inspection-list", "FEA-01")
    assert [row["result"] for row in history] == ["fail", "pass"]
    assert len(feature["inspections"]) == 2


def test_inspections_due_by_kind_interval(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_feature(cli)
    seed_feature(cli, "FEA-02", kind="rail", size_m="6")
    seed_feature(cli, "FEA-03", kind="halfpipe", size_m="30")
    assert answer(cli, 0, "terrain", "inspections-due", "--as-of", "2026-01-02") == []
    rows = answer(cli, 1, "terrain", "inspections-due", "--as-of", "2026-01-05")
    assert [(row["code"], row["overdue_days"]) for row in rows] == [
        ("FEA-01", 3),
        ("FEA-03", 3),
    ]
    _inspect(cli, "pass", "2026-01-05T08:00")
    rows = answer(cli, 1, "terrain", "inspections-due", "--as-of", "2026-01-05")
    assert [row["code"] for row in rows] == ["FEA-03"]
    # Retired features drop out of the due report entirely.
    cli.ok("terrain", "feature-status", "FEA-03", "retired")
    assert answer(cli, 0, "terrain", "inspections-due", "--as-of", "2026-01-05") == []


def test_feature_status_transitions_and_retired_terminal(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_feature(cli)
    assert cli.ok("terrain", "feature-status", "FEA-01", "maintenance")["status"] == ("maintenance")
    # Maintenance never goes straight back to the public.
    assert cli.error("terrain", "feature-status", "FEA-01", "open") == "invalid_state_transition"
    assert cli.ok("terrain", "feature-status", "FEA-01", "closed")["status"] == "closed"
    assert cli.ok("terrain", "feature-status", "FEA-01", "open")["status"] == "open"
    assert cli.ok("terrain", "feature-status", "FEA-01", "retired")["status"] == "retired"
    assert cli.error("terrain", "feature-status", "FEA-01", "open") == "invalid_state_transition"
    assert (
        cli.error(
            "terrain",
            "inspection-record",
            *flags(
                feature="FEA-01",
                member="M-01",
                result="pass",
                inspected_at="2026-01-05T08:00",
            ),
        )
        == "feature_retired"
    )


def test_closure_overlap_and_lifecycle_effects(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_feature(cli)
    closure = _closure(cli, "CLO-01", "2026-01-10", "2026-01-12")
    assert closure["status"] == "scheduled"
    assert closure["feature_code"] == "FEA-01"
    assert closure["zone_code"] == "TP-01"
    assert (
        cli.error(
            "terrain",
            "closure-add",
            "CLO-02",
            *flags(
                feature="FEA-01",
                starts_on="2026-01-12",
                ends_on="2026-01-14",
                reason="Overlap",
            ),
        )
        == "closure_overlap"
    )
    _closure(cli, "CLO-02", "2026-01-13", "2026-01-14")
    active = cli.ok("terrain", "closure-advance", "CLO-01", "active")
    assert active["status"] == "active"
    assert active["feature_status"] == "maintenance"
    done = cli.ok("terrain", "closure-advance", "CLO-01", "completed")
    assert done["feature_status"] == "closed"
    # CLO-02 is still scheduled, so neither a pass nor a flip reopens.
    passed = _inspect(cli, "pass", "2026-01-13T08:00")
    assert passed["feature_status"] == "closed"
    assert passed["blocked_by_closure"] is True
    assert cli.error("terrain", "feature-status", "FEA-01", "open") == "feature_closure_blocking"
    cli.ok("terrain", "closure-advance", "CLO-02", "cancelled")
    reopened = _inspect(cli, "pass", "2026-01-14T08:00")
    assert reopened["feature_status"] == "open"
    rows = cli.ok("terrain", "closure-list", "--feature", "FEA-01")
    assert [(row["code"], row["status"]) for row in rows] == [
        ("CLO-01", "completed"),
        ("CLO-02", "cancelled"),
    ]
    shown = cli.ok("terrain", "feature-show", "FEA-01", "--as-of", "2026-01-14")
    assert len(shown["closures"]) == 2
    assert shown["open_closures"] == 0


def test_closure_refusals(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_feature(cli)
    assert (
        cli.error(
            "terrain",
            "closure-add",
            "CLO-01",
            *flags(
                feature="FEA-01",
                starts_on="2026-01-12",
                ends_on="2026-01-10",
                reason="Backwards",
            ),
            exit_code=2,
        )
        == "closure_ends_before_starts"
    )
    _closure(cli, "CLO-01", "2026-01-10", "2026-01-12")
    cli.ok("terrain", "closure-advance", "CLO-01", "cancelled")
    assert cli.error("terrain", "closure-advance", "CLO-01", "active") == "invalid_state_transition"
    # A cancelled closure frees its window for a new one.
    again = _closure(cli, "CLO-02", "2026-01-11", "2026-01-13")
    assert again["status"] == "scheduled"
    cli.ok("terrain", "feature-status", "FEA-01", "retired")
    assert (
        cli.error(
            "terrain",
            "closure-add",
            "CLO-03",
            *flags(
                feature="FEA-01",
                starts_on="2026-02-01",
                ends_on="2026-02-02",
                reason="Too late",
            ),
        )
        == "feature_retired"
    )
    assert cli.error("terrain", "closure-advance", "CLO-99", "active") == ("closure_not_found")


def test_inspection_refusals(cli: Cli) -> None:
    seed_terrain_base(cli)
    seed_feature(cli)
    cli.ok(
        "member",
        "add",
        "M-02",
        *flags(name="Away Member", role="patroller", joined_on="2024-11-01", status="inactive"),
    )
    assert (
        cli.error(
            "terrain",
            "inspection-record",
            *flags(
                feature="FEA-01",
                member="M-02",
                result="pass",
                inspected_at="2026-01-03T08:00",
            ),
        )
        == "member_not_active"
    )
    assert (
        cli.error(
            "terrain",
            "inspection-record",
            *flags(
                feature="FEA-01",
                member="M-01",
                result="pass",
                inspected_at="2025-12-31T08:00",
            ),
            exit_code=2,
        )
        == "inspection_before_built"
    )
    _inspect(cli, "pass", "2026-01-03T08:00")
    assert (
        cli.error(
            "terrain",
            "inspection-record",
            *flags(
                feature="FEA-01",
                member="M-01",
                result="fail",
                inspected_at="2026-01-02T08:00",
            ),
        )
        == "inspection_out_of_order"
    )
