"""Handlers for the operations-analytics reports.

Declared as data through the shared handler factories. A report
exits 1 when its ``attention`` count is non-zero: the number names
exactly what needs a human, and a quiet report stays exit 0.
"""

from __future__ import annotations

from ridgeward import handlers_common as hc
from ridgeward import ops_lift_reports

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
