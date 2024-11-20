"""Handlers for avalanche control, materials, lift evacuation, and search."""

from __future__ import annotations

from ridgeward import (
    avalanche,
    avalanche_advance,
    avalanche_paths,
    avalanche_reports,
    evacplans,
    liftevac,
    liftevac_batches,
    liftevac_queries,
    materials,
    materials_movements,
    search_reports,
    searchareas,
    searchclues,
    searchops,
)
from ridgeward import handlers_common as hc

cmd_path_add = hc.write(
    avalanche_paths.create_path,
    "code",
    ("zone_code", "zone"),
    "name",
    hc.blank("aspect"),
    hc.NOTES,
)
cmd_path_list = hc.read(avalanche_paths.list_paths, "status", ("zone_code", "zone"))
cmd_mission_add = hc.write(
    avalanche.create_mission,
    "code",
    ("path_code", "path"),
    ("lead_member_code", "lead"),
    "method planned_at",
    hc.NOTES,
)
cmd_mission_list = hc.read(avalanche.list_missions, "status", ("path_code", "path"))
cmd_mission_show = hc.read(avalanche.get_mission, positional="code")
cmd_mission_advance = hc.write(
    avalanche_advance.advance_mission,
    "at result crown_depth_cm release_width_m",
    hc.blank("note"),
    positional="code status",
)
cmd_material_add = hc.write(
    materials.create_stock,
    "code kind name unit",
    ("quantity_on_hand", "quantity"),
    hc.blank("storage_location"),
    "low_threshold",
)
cmd_material_list = hc.read(
    materials.list_stock,
    "kind low_only",
    negative=hc.flag_rows_negative("low_only"),
)
cmd_material_move = hc.write(
    materials_movements.record_movement,
    ("stock_code", "stock"),
    ("movement_kind", "movement"),
    "quantity",
    ("mission_code", "mission"),
    "moved_at",
    hc.blank("note"),
)
cmd_material_movements = hc.read(materials_movements.list_movements, "limit", positional="stock")
cmd_avalanche_summary = hc.read(
    avalanche_reports.avalanche_summary, negative=hc.key_negative("low_stock")
)
cmd_path_history = hc.read(
    avalanche_reports.path_history,
    ("path_code", "path"),
    "as_of stale_after_days",
    negative=hc.key_negative("stale_count"),
)
cmd_evac_plan_add = hc.write(
    evacplans.create_plan,
    "code",
    ("zone_code", "zone"),
    "name",
    ("chair_count", "chairs"),
    "seats_per_chair",
    hc.NOTES,
)
cmd_evac_plan_list = hc.read(evacplans.list_plans, "status")
cmd_evac_start = hc.write(
    liftevac.start_event,
    "code",
    ("plan_code", "plan"),
    ("lead_member_code", "lead"),
    ("incident_code", "incident"),
    "started_at",
    hc.NOTES,
)
cmd_evac_list = hc.read(liftevac_queries.list_events, "status")
cmd_evac_show = hc.read(liftevac_queries.get_event, positional="code")
cmd_evac_batch = hc.write(
    liftevac_batches.record_batch,
    ("event_code", "event"),
    ("chair_number", "chair"),
    "evacuees lowered_at",
    hc.blank("note"),
)
cmd_evac_advance = hc.write(
    liftevac.advance_event,
    "at",
    hc.blank("note"),
    positional="code status",
)
cmd_evac_summary = hc.read(liftevac_queries.evac_summary)
cmd_search_op_add = hc.write(
    searchops.create_operation,
    "code",
    ("lead_member_code", "lead"),
    ("incident_code", "incident"),
    ("subject_description", "subject", hc.text_or_blank),
    hc.NOTES,
)
cmd_search_op_list = hc.read(searchops.list_operations, "status")


cmd_search_op_show = hc.detail(
    searchops.get_operation,
    ("areas", searchareas.list_areas, "operation_code"),
    ("summary", search_reports.operation_summary, None),
)


cmd_search_op_advance = hc.write(
    searchops.advance_operation,
    "at",
    hc.blank("note"),
    positional="code status",
)
cmd_search_area_add = hc.write(
    searchareas.create_area,
    "code",
    ("operation_code", "operation"),
    "name",
    ("zone_code", "zone"),
    "method priority",
    ("probability_percent", "probability"),
    hc.NOTES,
)
cmd_search_area_list = hc.read(searchareas.list_areas, ("operation_code", "operation"), "status")
cmd_search_area_assign = hc.write(
    searchareas.assign_area,
    ("area_code", "area"),
    ("team_code", "team"),
)
cmd_search_area_advance = hc.write(
    searchareas.advance_area,
    ("coverage_percent", "coverage"),
    hc.blank("note"),
    positional="code status",
)
cmd_search_clue_add = hc.write(
    searchclues.record_clue,
    ("operation_code", "operation"),
    "kind description",
    ("area_code", "area"),
    "significance found_at",
    hc.blank("location"),
    ("reported_by_member_code", "reported_by"),
    "verified",
)
cmd_search_clue_list = hc.read(searchclues.list_clues, "significance", positional="operation")
cmd_search_summary = hc.read(search_reports.operation_summary, positional="operation")
cmd_search_gaps = hc.read(
    search_reports.operation_gaps,
    positional="operation",
    negative=hc.key_negative("attention_count"),
)
