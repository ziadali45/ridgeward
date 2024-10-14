"""Handlers for the operations-analytics reports.

Declared as data through the shared handler factories. A report
exits 1 when its ``attention`` count is non-zero: the number names
exactly what needs a human, and a quiet report stays exit 0.
"""

from __future__ import annotations

from ridgeward import handlers_common as hc
from ridgeward import (
    ops_facility_procurement,
    ops_facility_reports,
    ops_fleet_forecast,
    ops_fleet_reports,
    ops_lift_forecast,
    ops_lift_reports,
    ops_people_hours,
    ops_people_reports,
    ops_people_training,
    ops_response_aid,
    ops_response_reports,
    ops_snow_bands,
    ops_snow_reports,
)

cmd_lift_downtime_pareto = hc.attention_read(ops_lift_reports.lift_downtime_pareto, "from_on to_on")
cmd_lift_defect_aging = hc.attention_read(ops_lift_reports.lift_defect_aging, "as_of")
cmd_lift_check_reliability = hc.attention_read(
    ops_lift_reports.lift_check_reliability, "from_on to_on"
)
cmd_lift_inspection_forecast = hc.attention_read(
    ops_lift_forecast.lift_inspection_forecast, "as_of within_days"
)
cmd_lift_capacity_exposure = hc.attention_read(
    ops_lift_forecast.lift_capacity_exposure, "from_on to_on"
)
cmd_snow_gun_efficiency = hc.attention_read(
    ops_snow_reports.snow_gun_efficiency, "from_on to_on max_litres_per_cm"
)
cmd_snow_source_endurance = hc.attention_read(
    ops_snow_reports.snow_source_endurance, "as_of lookback_days"
)
cmd_snow_plan_adherence = hc.attention_read(ops_snow_reports.snow_plan_adherence, "from_on to_on")
cmd_snow_wetbulb_bands = hc.attention_read(ops_snow_bands.snow_wetbulb_bands, "from_on to_on")
cmd_snow_gun_idle = hc.attention_read(ops_snow_bands.snow_gun_idle, "as_of idle_days")
cmd_facility_backlog_value = hc.attention_read(ops_facility_reports.facility_backlog_value, "as_of")
cmd_facility_cost_variance = hc.attention_read(
    ops_facility_reports.facility_cost_variance, "from_on to_on"
)
cmd_facility_inspection_forecast = hc.attention_read(
    ops_facility_reports.facility_inspection_forecast, "as_of within_days"
)
cmd_asset_warranty_horizon = hc.attention_read(
    ops_facility_procurement.asset_warranty_horizon, "as_of within_days"
)
cmd_procurement_vendor_scorecard = hc.attention_read(
    ops_facility_procurement.procurement_vendor_scorecard, "as_of"
)
cmd_fleet_cost_per_hour_trend = hc.attention_read(
    ops_fleet_reports.fleet_cost_per_hour_trend, "from_on to_on"
)
cmd_fleet_fuel_anomalies = hc.attention_read(
    ops_fleet_reports.fleet_fuel_anomalies, "from_on to_on"
)
cmd_fleet_work_backlog = hc.attention_read(ops_fleet_reports.fleet_work_backlog, "as_of")
cmd_fleet_parts_labour_mix = hc.attention_read(
    ops_fleet_forecast.fleet_parts_labour_mix, "from_on to_on"
)
cmd_fleet_maintenance_forecast = hc.attention_read(
    ops_fleet_forecast.fleet_maintenance_forecast, "as_of within_days"
)
cmd_cert_expiry_forecast = hc.attention_read(
    ops_people_reports.cert_expiry_forecast, "as_of within_days"
)
cmd_shift_fill_rate = hc.attention_read(ops_people_reports.shift_fill_rate, "from_on to_on")
cmd_member_hours_equity = hc.attention_read(ops_people_hours.member_hours_equity, "from_on to_on")
cmd_training_throughput = hc.attention_read(
    ops_people_training.training_throughput, "from_on to_on"
)
cmd_schedule_plan_risk = hc.attention_read(ops_people_training.schedule_plan_risk, "as_of")
cmd_k9_training_consistency = hc.attention_read(
    ops_response_reports.k9_training_consistency, "as_of days"
)
cmd_radio_channel_health = hc.attention_read(
    ops_response_reports.radio_channel_health, "as_of stale_hours"
)
cmd_volunteer_retention = hc.attention_read(
    ops_response_reports.volunteer_retention, "as_of quiet_days"
)
cmd_mutual_aid_lead_times = hc.attention_read(ops_response_aid.mutual_aid_lead_times, "as_of")
cmd_evacuation_performance = hc.attention_read(
    ops_response_aid.evacuation_performance, "from_on to_on"
)
