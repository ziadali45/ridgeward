"""Handlers for volunteers and safety campaigns/signage."""

from __future__ import annotations

from ridgeward import handlers_common as hc
from ridgeward import safety, safety_inspections, safety_signs, volunteer_hours, volunteers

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
    positional="code",
    fields=("orientation_on waiver_on emergency_contact",),
)
cmd_volunteer_status = hc.write(volunteers.set_volunteer_status, positional="code status")
cmd_volunteer_list = hc.read(volunteers.list_volunteers, fields=("status",))
cmd_volunteer_hours_log = hc.write(
    volunteer_hours.log_hours,
    fields=(
        ("volunteer_code", "volunteer"),
        "worked_on minutes activity",
        ("zone_code", "zone"),
        hc.NOTES,
    ),
)
cmd_volunteer_hours_list = hc.read(
    volunteer_hours.list_hours, fields=(("volunteer_code", "volunteer"), "activity")
)
cmd_volunteer_summary = hc.read(volunteer_hours.volunteer_summary)
cmd_campaign_add = hc.write(
    safety.create_campaign,
    fields=("code name theme starts_on ends_on status", hc.blank("audience"), hc.NOTES),
)
cmd_campaign_list = hc.read(safety.list_campaigns, fields=("status theme",))
cmd_campaign_status = hc.write(safety.set_campaign_status, positional="code status")
cmd_sign_add = hc.write(
    safety_signs.create_sign,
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
cmd_sign_list = hc.read(safety_signs.list_signs, fields=(("zone_code", "zone"), "status kind"))


cmd_sign_show = hc.detail(
    safety_signs.get_sign,
    ("inspections", safety_inspections.list_inspections, None),
    negative=hc.value_negative("status", "needs_repair"),
)


cmd_sign_inspect = hc.write(
    safety_inspections.inspect_sign,
    fields=(
        ("sign_code", "sign"),
        "condition action",
        ("inspector_code", "inspector"),
        "inspected_on interval_days",
        hc.NOTES,
    ),
    negative=hc.value_negative("sign_status", "needs_repair"),
)
cmd_sign_inspections = hc.read(safety_inspections.list_inspections, positional="sign")
cmd_sign_overdue = hc.read(safety_inspections.overdue_signs, negative=hc.rows_negative)
cmd_safety_summary = hc.read(
    safety_inspections.safety_summary,
    negative=hc.keys_negative("overdue_inspections", "needs_repair"),
)
