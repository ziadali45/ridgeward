"""Handlers for the operations-analytics reports.

Declared as data through the shared handler factories. A report
exits 1 when its ``attention`` count is non-zero: the number names
exactly what needs a human, and a quiet report stays exit 0.
"""

from __future__ import annotations

from ridgeward import handlers_common as hc
from ridgeward import (
    ops_facility_reports,
    ops_fleet_reports,
    ops_lift_reports,
    ops_people_reports,
    ops_response_reports,
    ops_snow_reports,
)

cmd_lift_downtime_pareto = hc.read(
    ops_lift_reports.lift_downtime_pareto,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_lift_defect_aging = hc.read(
    ops_lift_reports.lift_defect_aging,
    fields=("as_of",),
    negative=hc.key_negative("attention"),
)
cmd_lift_check_reliability = hc.read(
    ops_lift_reports.lift_check_reliability,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_lift_inspection_forecast = hc.read(
    ops_lift_reports.lift_inspection_forecast,
    fields=("as_of within_days",),
    negative=hc.key_negative("attention"),
)
cmd_lift_capacity_exposure = hc.read(
    ops_lift_reports.lift_capacity_exposure,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_snow_gun_efficiency = hc.read(
    ops_snow_reports.snow_gun_efficiency,
    fields=("from_on to_on max_litres_per_cm",),
    negative=hc.key_negative("attention"),
)
cmd_snow_source_endurance = hc.read(
    ops_snow_reports.snow_source_endurance,
    fields=("as_of lookback_days",),
    negative=hc.key_negative("attention"),
)
cmd_snow_plan_adherence = hc.read(
    ops_snow_reports.snow_plan_adherence,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_snow_wetbulb_bands = hc.read(
    ops_snow_reports.snow_wetbulb_bands,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_snow_gun_idle = hc.read(
    ops_snow_reports.snow_gun_idle,
    fields=("as_of idle_days",),
    negative=hc.key_negative("attention"),
)
cmd_facility_backlog_value = hc.read(
    ops_facility_reports.facility_backlog_value,
    fields=("as_of",),
    negative=hc.key_negative("attention"),
)
cmd_facility_cost_variance = hc.read(
    ops_facility_reports.facility_cost_variance,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_facility_inspection_forecast = hc.read(
    ops_facility_reports.facility_inspection_forecast,
    fields=("as_of within_days",),
    negative=hc.key_negative("attention"),
)
cmd_asset_warranty_horizon = hc.read(
    ops_facility_reports.asset_warranty_horizon,
    fields=("as_of within_days",),
    negative=hc.key_negative("attention"),
)
cmd_procurement_vendor_scorecard = hc.read(
    ops_facility_reports.procurement_vendor_scorecard,
    fields=("as_of",),
    negative=hc.key_negative("attention"),
)
cmd_fleet_cost_per_hour_trend = hc.read(
    ops_fleet_reports.fleet_cost_per_hour_trend,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_fleet_fuel_anomalies = hc.read(
    ops_fleet_reports.fleet_fuel_anomalies,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_fleet_work_backlog = hc.read(
    ops_fleet_reports.fleet_work_backlog,
    fields=("as_of",),
    negative=hc.key_negative("attention"),
)
cmd_fleet_parts_labour_mix = hc.read(
    ops_fleet_reports.fleet_parts_labour_mix,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_fleet_maintenance_forecast = hc.read(
    ops_fleet_reports.fleet_maintenance_forecast,
    fields=("as_of within_days",),
    negative=hc.key_negative("attention"),
)
cmd_cert_expiry_forecast = hc.read(
    ops_people_reports.cert_expiry_forecast,
    fields=("as_of within_days",),
    negative=hc.key_negative("attention"),
)
cmd_shift_fill_rate = hc.read(
    ops_people_reports.shift_fill_rate,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_member_hours_equity = hc.read(
    ops_people_reports.member_hours_equity,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_training_throughput = hc.read(
    ops_people_reports.training_throughput,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_schedule_plan_risk = hc.read(
    ops_people_reports.schedule_plan_risk,
    fields=("as_of",),
    negative=hc.key_negative("attention"),
)
cmd_k9_training_consistency = hc.read(
    ops_response_reports.k9_training_consistency,
    fields=("as_of days",),
    negative=hc.key_negative("attention"),
)
cmd_radio_channel_health = hc.read(
    ops_response_reports.radio_channel_health,
    fields=("as_of stale_hours",),
    negative=hc.key_negative("attention"),
)
cmd_volunteer_retention = hc.read(
    ops_response_reports.volunteer_retention,
    fields=("as_of quiet_days",),
    negative=hc.key_negative("attention"),
)
cmd_mutual_aid_lead_times = hc.read(
    ops_response_reports.mutual_aid_lead_times,
    fields=("as_of",),
    negative=hc.key_negative("attention"),
)
cmd_evacuation_performance = hc.read(
    ops_response_reports.evacuation_performance,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
