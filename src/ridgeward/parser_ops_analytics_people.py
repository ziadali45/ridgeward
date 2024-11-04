"""People and response leaves of the operations-analytics group.

Split from ``parser_ops_analytics``: certification, staffing,
training, K9, radio, volunteer, mutual-aid, and evacuation
reports declare their leaves here; plant and fleet reports
stay with the group adder there.
"""

from __future__ import annotations

from ridgeward import handlers_ops_analytics as h
from ridgeward.parser_spec import Leaf

PEOPLE_LEAVES: tuple[Leaf, ...] = (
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
