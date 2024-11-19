"""Handlers for guest-services commands.

Declared as data through the shared handler factories. The
problem answers exit 1: overdue feedback when asked for, live
accessibility requests still unassigned when asked for, the SLA
and retention reports while anything stands on them, and the
summary while its attention count is non-zero.
"""

from __future__ import annotations

from ridgeward import (
    guest_access,
    guest_access_create,
    guest_access_lifecycle,
    guest_feedback,
    guest_feedback_actions,
    guest_group_changes,
    guest_groups,
    guest_lost,
    guest_lost_outcomes,
    guest_reports,
    guest_satisfaction,
)
from ridgeward import handlers_common as hc

cmd_lost_add = hc.write(
    guest_lost.register_item,
    "kind description",
    ("distinguishing_detail", "detail"),
    hc.ZONE,
    ("storage_location", "storage"),
    "found_at",
    ("finder_name", "finder"),
    "estimated_value_cents retention_days",
    hc.NOTES,
    positional="code",
)
cmd_lost_list = hc.read(
    guest_lost.list_lost_items,
    "status kind",
    hc.ZONE,
    "valuable_only as_of search",
)
cmd_lost_show = hc.read(guest_lost.get_lost_item, "as_of", positional="code")
cmd_lost_claim = hc.write(
    guest_lost_outcomes.claim_item,
    ("claimant_name", "claimant"),
    "proof at",
    positional="code",
)
cmd_lost_return = hc.write(guest_lost_outcomes.return_item, "at supervisor_note", positional="code")
cmd_lost_dispose = hc.write(
    guest_lost_outcomes.dispose_item,
    "method on supervisor_note",
    positional="code",
)

cmd_feedback_add = hc.write(
    guest_feedback.record_feedback,
    "kind channel category severity",
    ("guest_name", "guest"),
    "contact summary received_at",
    hc.NOTES,
    positional="code",
)
cmd_feedback_list = hc.read(
    guest_feedback.list_feedback,
    "status kind category severity channel overdue_only as_of search",
    negative=hc.flag_rows_negative("overdue_only"),
)
cmd_feedback_show = hc.read(guest_feedback.get_feedback, positional="code")
cmd_feedback_respond = hc.write(
    guest_feedback_actions.respond_feedback,
    ("response_text", "response"),
    "at",
    positional="code",
)
cmd_feedback_escalate = hc.write(
    guest_feedback_actions.escalate_feedback,
    "reason at",
    positional="code",
)
cmd_feedback_close = hc.write(
    guest_feedback_actions.close_feedback,
    "at satisfaction_score",
    positional="code",
)

cmd_access_add = hc.write(
    guest_access_create.create_request,
    ("guest_name", "guest"),
    "kind starts_at ends_at",
    ("equipment_code", "equipment"),
    "companions needs",
    hc.NOTES,
    positional="code",
)
cmd_access_list = hc.read(
    guest_access.list_requests,
    "status kind",
    ("guide_code", "guide"),
    ("equipment_code", "equipment"),
    "from_on to_on unassigned_only search",
    negative=hc.flag_rows_negative("unassigned_only"),
)
cmd_access_show = hc.read(guest_access.get_request, positional="code")
cmd_access_assign = hc.write(
    guest_access_lifecycle.assign_guide,
    ("guide_code", "guide"),
    positional="code",
)
cmd_access_advance = hc.write(
    guest_access_lifecycle.advance_request,
    "status at",
    positional="code",
)

cmd_group_add = hc.write(
    guest_groups.create_group,
    "kind name",
    ("contact_name", "contact"),
    "visit_on headcount chaperone_count lunch_per_person_cents "
    "equipment_per_person_cents duration_hours",
    hc.NOTES,
    positional="code",
)
cmd_group_list = hc.read(guest_groups.list_groups, "status kind from_on to_on search")
cmd_group_show = hc.read(guest_groups.get_group, positional="code")
cmd_group_update = hc.write(
    guest_group_changes.update_group,
    "headcount chaperone_count lunch_per_person_cents equipment_per_person_cents visit_on",
    ("contact_name", "contact"),
    "notes",
    positional="code",
)
cmd_group_advance = hc.write(guest_group_changes.advance_group, "on", positional="code status")

cmd_summary = hc.attention_read(guest_reports.summary, "as_of")
cmd_sla_report = hc.read(guest_reports.sla_report, "as_of", negative=hc.rows_negative)
cmd_retention_report = hc.read(guest_reports.retention_report, "as_of", negative=hc.rows_negative)
cmd_satisfaction_report = hc.read(guest_satisfaction.satisfaction_report, "from_on to_on category")
