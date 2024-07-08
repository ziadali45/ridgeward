"""Handlers for incident debriefs, lessons, actions, and reviews.

Declared as data through the shared handler factories; only the
debrief detail, which composes attendees, lessons, and actions into
one record, stays explicit. Reports that surface work still owed --
overdue or blocked actions, stale actions, incidents missing a
closed debrief -- answer negative so schedulers can alert on them.
"""

from __future__ import annotations

import argparse

from ridgeward import (
    debrief_action_advance,
    debrief_action_reviews,
    debrief_actions,
    debrief_ageing,
    debrief_attendance,
    debrief_lessons,
    debrief_reports,
    debrief_status,
    debriefs,
)
from ridgeward import handlers_common as hc

cmd_debrief_add = hc.write(
    debriefs.create_debrief,
    fields=(
        "code",
        ("incident_code", "incident"),
        ("facilitator_code", "facilitator"),
        "scheduled_at",
    ),
)
cmd_debrief_list = hc.read(
    debriefs.list_debriefs,
    fields=(
        "status",
        ("incident_code", "incident"),
        ("facilitator_code", "facilitator"),
        "overdue_only as_of",
    ),
    negative=hc.flag_rows_negative("overdue_only"),
)
cmd_debrief_hold = hc.write(
    debrief_status.hold_debrief, positional="code", fields=("held_at summary",)
)
cmd_debrief_close = hc.write(
    debrief_status.close_debrief, positional="code", fields=("summary no_lessons",)
)
cmd_debrief_cancel = hc.write(debrief_status.cancel_debrief, positional="code", fields=("reason",))
cmd_attendee_add = hc.write(
    debrief_attendance.add_attendee,
    fields=(
        ("debrief_code", "debrief"),
        ("member_code", "member"),
        "role attended",
    ),
)
cmd_attendee_list = hc.read(
    debrief_attendance.list_attendees, fields=(("debrief_code", "debrief"),)
)
cmd_attendee_mark = hc.write(
    debrief_attendance.mark_attendance,
    fields=(
        ("debrief_code", "debrief"),
        ("member_code", "member"),
        "attended",
    ),
)
cmd_lesson_add = hc.write(
    debrief_lessons.add_lesson,
    fields=(
        ("debrief_code", "debrief"),
        "category severity text",
        ("recorded_by_code", "recorded_by"),
    ),
)
cmd_lesson_list = hc.read(
    debrief_lessons.list_lessons,
    fields=(
        ("debrief_code", "debrief"),
        "category severity incident_severity search",
    ),
)
cmd_lesson_summary = hc.read(debrief_lessons.lesson_summary, fields=(("debrief_code", "debrief"),))
cmd_action_add = hc.write(
    debrief_actions.create_action,
    fields=(
        "code",
        ("debrief_code", "debrief"),
        "title",
        ("owner_code", "owner"),
        "due_on priority lesson_id",
    ),
)
cmd_action_list = hc.read(
    debrief_actions.list_actions,
    fields=(
        "status",
        ("owner_code", "owner"),
        ("debrief_code", "debrief"),
        "priority overdue_only as_of",
    ),
    negative=hc.flag_rows_negative("overdue_only"),
)
cmd_action_advance = hc.write(
    debrief_action_advance.advance_action,
    positional="code status",
    fields=("evidence reason completed_on",),
)


def _overdue_or_blocked(payload: object, _args: argparse.Namespace) -> bool:
    if not isinstance(payload, dict):
        return False
    return bool(payload.get("overdue_count")) or bool(payload.get("at_risk_count"))


cmd_action_overdue = hc.read(
    debrief_action_reviews.overdue_actions, fields=("as_of",), negative=_overdue_or_blocked
)
cmd_owner_workload = hc.read(debrief_action_reviews.owner_workload, fields=("as_of",))
cmd_review_add = hc.write(
    debrief_action_reviews.add_review,
    fields=(
        ("action_code", "action"),
        ("reviewer_code", "reviewer"),
        "verdict note reviewed_at",
    ),
)
cmd_review_list = hc.read(debrief_action_reviews.list_reviews, fields=(("action_code", "action"),))
cmd_stale = hc.read(
    debrief_action_reviews.stale_actions, fields=("as_of",), negative=hc.rows_negative
)
cmd_summary = hc.read(debrief_reports.summary, fields=("as_of",))
cmd_coverage = hc.read(
    debrief_reports.coverage,
    fields=("from_on to_on",),
    negative=hc.key_negative("missing_count"),
)
cmd_facilitator_load = hc.read(debrief_reports.facilitator_load)
cmd_action_ageing = hc.read(
    debrief_ageing.action_ageing,
    fields=("as_of",),
    negative=hc.key_negative("urgent_overdue_count"),
)
cmd_lesson_linkage = hc.read(
    debrief_ageing.lesson_linkage,
    negative=hc.key_negative("unlinked_serious_count"),
)


cmd_debrief_show = hc.detail(
    debriefs.get_debrief,
    ("attendees", debrief_attendance.list_attendees, None),
    ("lessons", debrief_lessons.list_lessons, "debrief_code"),
    ("actions", debrief_actions.list_actions, "debrief_code"),
)
