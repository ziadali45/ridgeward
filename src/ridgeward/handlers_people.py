"""Handlers for volunteers and safety campaigns/signage."""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import safety, volunteers
from ridgeward.config import Settings
from ridgeward.handlers_common import Result
from ridgeward.store import Store

cmd_volunteer_add = hc.write(
    volunteers.create_volunteer,
    fields=(
        "code name",
        hc.blank("email"),
        hc.blank("phone"),
        "joined_on orientation_on waiver_on",
        hc.blank("emergency_contact"),
        hc.NOTES,
    ),
)
cmd_volunteer_update = hc.write(
    volunteers.update_onboarding,
    positional=("code",),
    fields=("orientation_on waiver_on emergency_contact",),
)
cmd_volunteer_status = hc.write(volunteers.set_volunteer_status, positional=("code", "status"))
cmd_volunteer_list = hc.read(volunteers.list_volunteers, fields=("status",))
cmd_volunteer_hours_log = hc.write(
    volunteers.log_hours,
    fields=(
        ("volunteer_code", "volunteer"),
        "worked_on minutes activity",
        ("zone_code", "zone"),
        hc.NOTES,
    ),
)
cmd_volunteer_hours_list = hc.read(
    volunteers.list_hours, fields=(("volunteer_code", "volunteer"), "activity")
)
cmd_volunteer_summary = hc.read(volunteers.volunteer_summary)
cmd_campaign_add = hc.write(
    safety.create_campaign,
    fields=("code name theme starts_on ends_on status", hc.blank("audience"), hc.NOTES),
)
cmd_campaign_list = hc.read(safety.list_campaigns, fields=("status theme",))
cmd_campaign_status = hc.write(safety.set_campaign_status, positional=("code", "status"))
cmd_sign_add = hc.write(
    safety.create_sign,
    fields=(
        "code",
        ("zone_code", "zone"),
        "kind message",
        ("campaign_code", "campaign"),
        "installed_on",
        ("inspection_interval_days", "interval_days"),
        hc.NOTES,
    ),
)
cmd_sign_list = hc.read(safety.list_signs, fields=(("zone_code", "zone"), "status kind"))


def cmd_sign_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    sign = safety.get_sign(store.conn, args.code)
    sign["inspections"] = safety.list_inspections(store.conn, args.code)
    return sign, 1 if sign["status"] == "needs_repair" else 0


cmd_sign_inspect = hc.write(
    safety.inspect_sign,
    fields=(
        ("sign_code", "sign"),
        "condition action",
        ("inspector_code", "inspector"),
        "inspected_on interval_days",
        hc.NOTES,
    ),
    negative=hc.value_negative("sign_status", "needs_repair"),
)
cmd_sign_inspections = hc.read(safety.list_inspections, positional=("sign",))
cmd_sign_overdue = hc.read(safety.overdue_signs, negative=hc.rows_negative)
cmd_safety_summary = hc.read(
    safety.safety_summary, negative=hc.keys_negative("overdue_inspections", "needs_repair")
)
