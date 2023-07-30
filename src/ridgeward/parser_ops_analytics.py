"""Argument definitions for the operations-analytics group.

Cross-area quality reports -- Pareto downtime, efficiency, expiry
forecasts, aging, scorecards -- live under ``ops`` so a manager can
walk them without visiting every domain group. Each leaf is one
data row in the spec language shared with the terrain parser.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_ops_analytics as h
from ridgeward import vocab_ops
from ridgeward.parser_terrain import add_spec_argument

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "lift-downtime-pareto",
        "hold downtime by reason with cumulative share; exits 1 on concentration",
        h.cmd_lift_downtime_pareto,
        "--from-on --to-on",
    ),
    (
        "lift-defect-aging",
        "open lift defects by age bucket and severity; exits 1 past 30 days",
        h.cmd_lift_defect_aging,
        "--as-of",
    ),
    (
        "lift-check-reliability",
        "pre-operation check pass rates per lift; exits 1 under 90 percent",
        h.cmd_lift_check_reliability,
        "--from-on --to-on",
    ),
    (
        "lift-inspection-forecast",
        "inspection due forecast per lift and kind; exits 1 on overdue/never",
        h.cmd_lift_inspection_forecast,
        "--as-of --within-days:int",
    ),
    (
        "lift-capacity-exposure",
        "rider places offered and lost to holds; exits 1 at a tenth lost",
        h.cmd_lift_capacity_exposure,
        "--from-on --to-on",
    ),
    (
        "snow-gun-efficiency",
        "water and energy per centimetre per gun; exits 1 over the ceiling",
        h.cmd_snow_gun_efficiency,
        "--from-on --to-on --max-litres-per-cm:int",
    ),
    (
        "snow-source-endurance",
        "days of water left per source at recent net draw; exits 1 under 3",
        h.cmd_snow_source_endurance,
        "--as-of --lookback-days:int",
    ),
    (
        "snow-plan-adherence",
        "planned versus actual start, duration, water; exits 1 on drift",
        h.cmd_snow_plan_adherence,
        "--from-on --to-on",
    ),
    (
        "snow-wetbulb-bands",
        "snowmaking efficiency by wet-bulb band; exits 1 on warm-band cost",
        h.cmd_snow_wetbulb_bands,
        "--from-on --to-on",
    ),
    (
        "snow-gun-idle",
        "ready guns without a recent completed run; exits 1 when idle",
        h.cmd_snow_gun_idle,
        "--as-of --idle-days:int",
    ),
    (
        "facility-backlog-value",
        "open facility work valued by priority; exits 1 on blocked/urgent",
        h.cmd_facility_backlog_value,
        "--as-of",
    ),
    (
        "facility-cost-variance",
        "estimate versus actual cost by category; exits 1 over 20 percent",
        h.cmd_facility_cost_variance,
        "--from-on --to-on",
    ),
    (
        "facility-inspection-forecast",
        "inspection due forecast per facility; exits 1 on overdue/never",
        h.cmd_facility_inspection_forecast,
        "--as-of --within-days:int",
    ),
    (
        "asset-warranty-horizon",
        "warranty expiry forecast with value at risk; exits 1 on expired",
        h.cmd_asset_warranty_horizon,
        "--as-of --within-days:int",
    ),
    (
        "procurement-vendor-scorecard",
        "vendor lead time, fill rate, overdue orders; exits 1 on overdue",
        h.cmd_procurement_vendor_scorecard,
        "--as-of",
    ),
    (
        "fleet-cost-per-hour-trend",
        "monthly cost per engine hour; exits 1 on a quarter rise",
        h.cmd_fleet_cost_per_hour_trend,
        "--from-on --to-on",
    ),
    (
        "fleet-fuel-anomalies",
        "fill-to-fill consumption versus median; exits 1 on anomalies",
        h.cmd_fleet_fuel_anomalies,
        "--from-on --to-on",
    ),
    (
        "fleet-work-backlog",
        "open workshop orders aged by priority; exits 1 on drift",
        h.cmd_fleet_work_backlog,
        "--as-of",
    ),
    (
        "fleet-parts-labour-mix",
        "parts versus labour spend per vehicle; exits 1 on labour-heavy",
        h.cmd_fleet_parts_labour_mix,
        "--from-on --to-on",
    ),
    (
        "fleet-maintenance-forecast",
        "scheduled maintenance by date/odometer; exits 1 on overdue",
        h.cmd_fleet_maintenance_forecast,
        "--as-of --within-days:int",
    ),
    (
        "cert-expiry-forecast",
        "certification expiry and sole-holder risk; exits 1 on risk",
        h.cmd_cert_expiry_forecast,
        "--as-of --within-days:int",
    ),
    (
        "shift-fill-rate",
        "minimum staffing versus assigned by zone; exits 1 understaffed",
        h.cmd_shift_fill_rate,
        "--from-on --to-on",
    ),
    (
        "member-hours-equity",
        "assigned minutes per member and spread; exits 1 when lopsided",
        h.cmd_member_hours_equity,
        "--from-on --to-on",
    ),
    (
        "training-throughput",
        "sessions, seat use, attendance by cert kind; exits 1 under 70",
        h.cmd_training_throughput,
        "--from-on --to-on",
    ),
    (
        "schedule-plan-risk",
        "unfilled plan seats by role and plan; exits 1 on risky gaps",
        h.cmd_schedule_plan_risk,
        "--as-of",
    ),
    (
        "k9-training-consistency",
        "training minutes versus target per dog; exits 1 under target",
        h.cmd_k9_training_consistency,
        "--as-of --days:int",
    ),
    (
        "radio-channel-health",
        "check quality and recency per channel; exits 1 on stale/dead",
        h.cmd_radio_channel_health,
        "--as-of --stale-hours:int",
    ),
    (
        "volunteer-retention",
        "hours, onboarding, quiet attrition; exits 1 on drift/gaps",
        h.cmd_volunteer_retention,
        "--as-of --quiet-days:int",
    ),
    (
        "mutual-aid-lead-times",
        "aid lead time and outcomes by agency; exits 1 on overdue need",
        h.cmd_mutual_aid_lead_times,
        "--as-of",
    ),
    (
        "evacuation-performance",
        "evacuation pace per chair and stale events; exits 1 on stale",
        h.cmd_evacuation_performance,
        "--from-on --to-on",
    ),
)


def add_ops_analytics_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("ops", help="operations quality analytics across areas")
    g = group.add_subparsers(dest="ops_command", required=True)
    for leaf_name, leaf_help, handler, spec in _LEAVES:
        leaf = g.add_parser(leaf_name, help=leaf_help)
        for token in spec.split():
            add_spec_argument(leaf, token, vocab_ops)
        leaf.set_defaults(handler=handler)
