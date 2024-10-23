"""Handlers for boundary and terrain-park commands.

Declared as data through the shared handler factories; only the
segment and feature details (which compose history) stay explicit.
Overdue reports answer negative (exit 1) when they find anything.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    terrain_boundary,
    terrain_boundary_checks,
    terrain_closure_flow,
    terrain_closures,
    terrain_feature_create,
    terrain_feature_update,
    terrain_features,
    terrain_history,
    terrain_inspections,
    terrain_repair_flow,
    terrain_repairs,
    terrain_reports,
    terrain_segment_updates,
    terrain_sweep,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_segment_add = hc.write(
    terrain_boundary.create_segment,
    fields=(
        "code",
        ("zone_code", "zone"),
        "name kind length_m check_interval_days installed_on",
        hc.NOTES,
    ),
)
cmd_segment_list = hc.read(
    terrain_boundary.list_segments,
    fields=("status kind", hc.ZONE, "overdue_only as_of search"),
    negative=hc.flag_rows_negative("overdue_only"),
)
cmd_segment_status = hc.write(terrain_segment_updates.set_segment_status, positional="code status")
cmd_check_record = hc.write(
    terrain_boundary_checks.record_check,
    fields=(
        ("segment_code", "segment"),
        ("member_code", "member"),
        "result checked_at",
        hc.blank("condition_notes"),
    ),
)
cmd_check_list = hc.read(terrain_boundary_checks.list_checks, positional="segment")
cmd_checks_overdue = hc.read(
    terrain_boundary_checks.overdue_checks, fields=("as_of",), negative=hc.rows_negative
)
cmd_repair_add = hc.write(
    terrain_repairs.create_repair,
    fields=(
        "code",
        ("segment_code", "segment"),
        "title",
        ("assigned_member_code", "assigned"),
        "priority opened_on due_on",
        hc.NOTES,
    ),
)
cmd_repair_list = hc.read(
    terrain_repairs.list_repairs,
    fields=(
        "status priority",
        ("segment_code", "segment"),
        ("assigned_member_code", "assigned"),
        "overdue_only as_of search",
    ),
    negative=hc.flag_rows_negative("overdue_only"),
)
cmd_repair_advance = hc.write(
    terrain_repair_flow.advance_repair, positional="code status", fields=("on",)
)
cmd_feature_add = hc.write(
    terrain_feature_create.create_feature,
    fields=(
        "code",
        ("zone_code", "zone"),
        "name kind size_m difficulty built_on",
        hc.NOTES,
    ),
)
cmd_feature_list = hc.read(
    terrain_features.list_features,
    fields=("status kind difficulty", hc.ZONE, "overdue_only as_of search"),
    negative=hc.flag_rows_negative("overdue_only"),
)
cmd_feature_status = hc.write(terrain_features.set_feature_status, positional="code status")
cmd_inspection_record = hc.write(
    terrain_inspections.record_inspection,
    fields=(
        ("feature_code", "feature"),
        ("member_code", "member"),
        "result inspected_at landing_condition",
        hc.NOTES,
    ),
)
cmd_inspection_list = hc.read(terrain_inspections.list_inspections, positional="feature")
cmd_inspections_due = hc.read(
    terrain_inspections.inspections_due, fields=("as_of",), negative=hc.rows_negative
)
cmd_closure_add = hc.write(
    terrain_closures.create_closure,
    fields=("code", ("feature_code", "feature"), "starts_on ends_on reason", hc.NOTES),
)
cmd_closure_list = hc.read(
    terrain_closures.list_closures,
    fields=("status", ("feature_code", "feature"), "search"),
)
cmd_closure_advance = hc.write(terrain_closure_flow.advance_closure, positional="code status")
cmd_summary = hc.read(terrain_reports.summary, fields=("as_of",))
cmd_readiness = hc.read(
    terrain_reports.readiness,
    fields=("as_of",),
    negative=hc.key_negative("readiness_failures"),
)


def _history_stats(rows: list[dict[str, object]]) -> dict[str, object]:
    """Pass rate and current failure streak from an event history."""
    results = [str(row["result"]) for row in rows]
    streak = 0
    for result in reversed(results):
        if result != "fail":
            break
        streak += 1
    passes = results.count("pass")
    return {
        "pass_rate_pct": round(100.0 * passes / len(results), 1) if results else None,
        "consecutive_failures": streak,
    }


def cmd_segment_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    segment = terrain_boundary.get_segment(store.conn, args.code, as_of=args.as_of)
    checks = terrain_boundary_checks.list_checks(store.conn, args.code)
    segment["checks"] = checks
    segment["repairs"] = terrain_repairs.list_repairs(store.conn, segment_code=args.code)
    segment.update(_history_stats(checks))
    return segment, 0


def cmd_feature_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    feature = terrain_features.get_feature(store.conn, args.code, as_of=args.as_of)
    inspections = terrain_inspections.list_inspections(store.conn, args.code)
    feature["inspections"] = inspections
    feature["closures"] = terrain_closures.list_closures(store.conn, feature_code=args.code)
    feature.update(_history_stats(inspections))
    return feature, 0


cmd_segment_update = hc.write(
    terrain_segment_updates.update_segment,
    positional="code",
    fields=("name length_m check_interval_days", hc.NOTES),
)
cmd_feature_update = hc.write(
    terrain_feature_update.update_feature,
    positional="code",
    fields=("name size_m difficulty", hc.NOTES),
)
cmd_repair_show = hc.read(terrain_repairs.get_repair, positional="code")
cmd_repair_assign = hc.write(
    terrain_repair_flow.assign_repair,
    positional="code",
    fields=(("assigned_member_code", "assigned"),),
)
cmd_closure_show = hc.read(terrain_closures.get_closure, positional="code")
cmd_closure_sync = hc.write(terrain_closure_flow.sync_closures, fields=("on",))
cmd_sweep = hc.read(terrain_sweep.sweep, fields=("as_of",), negative=hc.rows_negative)
cmd_workload = hc.read(terrain_history.workload, fields=("as_of days",))
cmd_closure_history = hc.read(
    terrain_history.closure_history,
    fields=("as_of",),
    negative=hc.key_negative("overdue_count"),
)
