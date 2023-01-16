"""Terrain-park features, inspections, and maintenance closures."""

from __future__ import annotations

from conftest import (
    Cli,
    add_closure,
    answer,
    flags,
    inspect_feature,
    seed_feature,
    seed_terrain_base,
    terrain_error,
    terrain_validation_error,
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
    trail = flags(zone="T-01", name="Trail jump", kind="jump", size_m="5")
    terrain_validation_error(cli, "zone_not_terrain_park", "feature-add", "FEA-09", *trail)
    dupe = flags(zone="TP-01", name="Dupe", kind="rail", size_m="5")
    terrain_error(cli, "duplicate_feature_code", "feature-add", "FEA-01", *dupe)
    rail = seed_feature(cli, "FEA-02", kind="rail", size_m="6")
    assert rail["inspection_interval_days"] == 7
    assert rail["next_inspection_due_on"] == "2026-01-08"
    rows = cli.ok("terrain", "feature-list", "--kind", "rail")
    assert [row["code"] for row in rows] == ["FEA-02"]
    shown = cli.ok("terrain", "feature-show", "FEA-01", "--as-of", "2026-01-01")
    assert shown["inspections"] == []
    assert shown["closures"] == []
    terrain_error(cli, "feature_not_found", "feature-show", "FEA-99")


def test_failed_inspection_closes_and_pass_reopens(park_cli: Cli) -> None:
    failed = inspect_feature(park_cli, "fail", "2026-01-03T08:00", landing_condition="rutted")
    assert failed["feature_status"] == "closed"
    assert failed["landing_condition"] == "rutted"
    assert failed["blocked_by_closure"] is False
    # The manual flip cannot override the failed inspection.
    terrain_error(park_cli, "feature_inspection_failed", "feature-status", "FEA-01", "open")
    passed = inspect_feature(park_cli, "pass", "2026-01-04T08:00", landing_condition="good")
    assert passed["feature_status"] == "open"
    feature = park_cli.ok("terrain", "feature-show", "FEA-01", "--as-of", "2026-01-04")
    assert feature["status"] == "open"
    assert feature["last_inspected_on"] == "2026-01-04"
    assert feature["next_inspection_due_on"] == "2026-01-05"
    history = park_cli.ok("terrain", "inspection-list", "FEA-01")
    assert [row["result"] for row in history] == ["fail", "pass"]
    assert len(feature["inspections"]) == 2


def test_inspections_due_by_kind_interval(park_cli: Cli) -> None:
    seed_feature(park_cli, "FEA-02", kind="rail", size_m="6")
    seed_feature(park_cli, "FEA-03", kind="halfpipe", size_m="30")
    assert answer(park_cli, 0, "terrain", "inspections-due", "--as-of", "2026-01-02") == []
    rows = answer(park_cli, 1, "terrain", "inspections-due", "--as-of", "2026-01-05")
    assert [(row["code"], row["overdue_days"]) for row in rows] == [
        ("FEA-01", 3),
        ("FEA-03", 3),
    ]
    inspect_feature(park_cli, "pass", "2026-01-05T08:00")
    rows = answer(park_cli, 1, "terrain", "inspections-due", "--as-of", "2026-01-05")
    assert [row["code"] for row in rows] == ["FEA-03"]
    # Retired features drop out of the due report entirely.
    park_cli.ok("terrain", "feature-status", "FEA-03", "retired")
    assert answer(park_cli, 0, "terrain", "inspections-due", "--as-of", "2026-01-05") == []


def test_feature_status_transitions_and_retired_terminal(park_cli: Cli) -> None:
    moved = park_cli.ok("terrain", "feature-status", "FEA-01", "maintenance")
    assert moved["status"] == "maintenance"
    # Maintenance never goes straight back to the public.
    terrain_error(park_cli, "invalid_state_transition", "feature-status", "FEA-01", "open")
    assert park_cli.ok("terrain", "feature-status", "FEA-01", "closed")["status"] == "closed"
    assert park_cli.ok("terrain", "feature-status", "FEA-01", "open")["status"] == "open"
    assert park_cli.ok("terrain", "feature-status", "FEA-01", "retired")["status"] == "retired"
    terrain_error(park_cli, "invalid_state_transition", "feature-status", "FEA-01", "open")
    attempt = flags(feature="FEA-01", member="M-01", result="pass", inspected_at="2026-01-05T08:00")
    terrain_error(park_cli, "feature_retired", "inspection-record", *attempt)


def test_closure_overlap_and_lifecycle_effects(park_cli: Cli) -> None:
    closure = add_closure(park_cli, "CLO-01", "2026-01-10", "2026-01-12")
    assert closure["status"] == "scheduled"
    assert closure["feature_code"] == "FEA-01"
    assert closure["zone_code"] == "TP-01"
    overlap = flags(
        feature="FEA-01", starts_on="2026-01-12", ends_on="2026-01-14", reason="Overlap"
    )
    terrain_error(park_cli, "closure_overlap", "closure-add", "CLO-02", *overlap)
    add_closure(park_cli, "CLO-02", "2026-01-13", "2026-01-14")
    active = park_cli.ok("terrain", "closure-advance", "CLO-01", "active")
    assert active["status"] == "active"
    assert active["feature_status"] == "maintenance"
    done = park_cli.ok("terrain", "closure-advance", "CLO-01", "completed")
    assert done["feature_status"] == "closed"
    # CLO-02 is still scheduled, so neither a pass nor a flip reopens.
    passed = inspect_feature(park_cli, "pass", "2026-01-13T08:00")
    assert passed["feature_status"] == "closed"
    assert passed["blocked_by_closure"] is True
    terrain_error(park_cli, "feature_closure_blocking", "feature-status", "FEA-01", "open")
    park_cli.ok("terrain", "closure-advance", "CLO-02", "cancelled")
    reopened = inspect_feature(park_cli, "pass", "2026-01-14T08:00")
    assert reopened["feature_status"] == "open"
    rows = park_cli.ok("terrain", "closure-list", "--feature", "FEA-01")
    assert [(row["code"], row["status"]) for row in rows] == [
        ("CLO-01", "completed"),
        ("CLO-02", "cancelled"),
    ]
    shown = park_cli.ok("terrain", "feature-show", "FEA-01", "--as-of", "2026-01-14")
    assert len(shown["closures"]) == 2
    assert shown["open_closures"] == 0


def test_closure_refusals(park_cli: Cli) -> None:
    backwards = flags(
        feature="FEA-01", starts_on="2026-01-12", ends_on="2026-01-10", reason="Backwards"
    )
    terrain_validation_error(
        park_cli, "closure_ends_before_starts", "closure-add", "CLO-01", *backwards
    )
    add_closure(park_cli, "CLO-01", "2026-01-10", "2026-01-12")
    park_cli.ok("terrain", "closure-advance", "CLO-01", "cancelled")
    terrain_error(park_cli, "invalid_state_transition", "closure-advance", "CLO-01", "active")
    # A cancelled closure frees its window for a new one.
    again = add_closure(park_cli, "CLO-02", "2026-01-11", "2026-01-13")
    assert again["status"] == "scheduled"
    park_cli.ok("terrain", "feature-status", "FEA-01", "retired")
    late = flags(feature="FEA-01", starts_on="2026-02-01", ends_on="2026-02-02", reason="Too late")
    terrain_error(park_cli, "feature_retired", "closure-add", "CLO-03", *late)
    terrain_error(park_cli, "closure_not_found", "closure-advance", "CLO-99", "active")


def test_inspection_refusals(park_cli: Cli) -> None:
    park_cli.ok(
        "member",
        "add",
        "M-02",
        *flags(name="Away Member", role="patroller", joined_on="2024-11-01", status="inactive"),
    )

    def attempt(member: str, at: str) -> tuple[str, ...]:
        return flags(feature="FEA-01", member=member, result="pass", inspected_at=at)

    terrain_error(
        park_cli, "member_not_active", "inspection-record", *attempt("M-02", "2026-01-03T08:00")
    )
    terrain_validation_error(
        park_cli,
        "inspection_before_built",
        "inspection-record",
        *attempt("M-01", "2025-12-31T08:00"),
    )
    inspect_feature(park_cli, "pass", "2026-01-03T08:00")
    terrain_error(
        park_cli,
        "inspection_out_of_order",
        "inspection-record",
        *attempt("M-01", "2026-01-02T08:00"),
    )


def test_feature_update_and_closure_sync(park_cli: Cli) -> None:
    inspect_feature(park_cli, "fail", "2026-01-03T08:00")
    updated = park_cli.ok(
        "terrain", "feature-update", "FEA-01", "--size-m", "14", "--difficulty", "extra_large"
    )
    assert updated["size_m"] == 14
    assert updated["difficulty"] == "extra_large"
    assert updated["inspections_total"] == 1
    assert updated["inspections_failed"] == 1
    assert updated["last_inspection_result"] == "fail"
    terrain_validation_error(park_cli, "no_changes", "feature-update", "FEA-01")
    add_closure(park_cli, "CLO-01", "2026-01-10", "2026-01-12")
    add_closure(park_cli, "CLO-02", "2026-01-05", "2026-01-06")
    synced = park_cli.ok("terrain", "closure-sync", "--on", "2026-01-11")
    assert synced == {"on": "2026-01-11", "activated": ["CLO-01"], "completed": ["CLO-02"]}
    shown = park_cli.ok("terrain", "closure-show", "CLO-01")
    assert shown["status"] == "active"
    feature = park_cli.ok("terrain", "feature-show", "FEA-01", "--as-of", "2026-01-11")
    assert feature["status"] == "maintenance"
    again = park_cli.ok("terrain", "closure-sync", "--on", "2026-01-11")
    assert again == {"on": "2026-01-11", "activated": [], "completed": []}
    ended = park_cli.ok("terrain", "closure-sync", "--on", "2026-01-13")
    assert ended["completed"] == ["CLO-01"]
    feature = park_cli.ok("terrain", "feature-show", "FEA-01", "--as-of", "2026-01-13")
    assert feature["status"] == "closed"
    park_cli.ok("terrain", "feature-status", "FEA-01", "retired")
    terrain_error(park_cli, "feature_retired", "feature-update", "FEA-01", "--size-m", "9")
