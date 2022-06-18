"""Handlers for incident debriefs, lessons, actions, and reviews.

Declared as data through the shared handler factories; only the
debrief detail, which composes attendees, lessons, and actions into
one record, stays explicit. Reports that surface work still owed --
overdue or blocked actions, stale actions, incidents missing a
closed debrief -- answer negative so schedulers can alert on them.
"""

from __future__ import annotations

import argparse

from ridgeward import debrief_actions, debrief_lessons, debrief_reports, debriefs
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.store import Store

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
    debriefs.hold_debrief, positional=("code",), fields=("held_at", "summary")
)
cmd_debrief_close = hc.write(
    debriefs.close_debrief, positional=("code",), fields=("summary", "no_lessons")
)
cmd_debrief_cancel = hc.write(debriefs.cancel_debrief, positional=("code",), fields=("reason",))
cmd_attendee_add = hc.write(
    debriefs.add_attendee,
    fields=(
        ("debrief_code", "debrief"),
        ("member_code", "member"),
        "role attended",
    ),
)
cmd_attendee_list = hc.read(debriefs.list_attendees, fields=(("debrief_code", "debrief"),))
cmd_attendee_mark = hc.write(
    debriefs.mark_attendance,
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
    debrief_actions.advance_action,
    positional=("code", "status"),
    fields=("evidence", "reason", "completed_on"),
)


def _overdue_or_blocked(payload: object, _args: argparse.Namespace) -> bool:
    if not isinstance(payload, dict):
        return False
    return bool(payload.get("overdue_count")) or bool(payload.get("at_risk_count"))


cmd_action_overdue = hc.read(
    debrief_actions.overdue_actions, fields=("as_of",), negative=_overdue_or_blocked
)
cmd_owner_workload = hc.read(debrief_actions.owner_workload, fields=("as_of",))
cmd_review_add = hc.write(
    debrief_actions.add_review,
    fields=(
        ("action_code", "action"),
        ("reviewer_code", "reviewer"),
        "verdict note reviewed_at",
    ),
)
cmd_review_list = hc.read(debrief_actions.list_reviews, fields=(("action_code", "action"),))
cmd_stale = hc.read(debrief_actions.stale_actions, fields=("as_of",), negative=hc.rows_negative)
cmd_summary = hc.read(debrief_reports.summary, fields=("as_of",))
cmd_coverage = hc.read(
    debrief_reports.coverage,
    fields=("from_on", "to_on"),
    negative=hc.key_negative("missing_count"),
)
cmd_facilitator_load = hc.read(debrief_reports.facilitator_load)


def cmd_debrief_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    debrief = debriefs.get_debrief(store.conn, args.code)
    debrief["attendees"] = debriefs.list_attendees(store.conn, args.code)
    debrief["lessons"] = debrief_lessons.list_lessons(store.conn, debrief_code=args.code)
    debrief["actions"] = debrief_actions.list_actions(store.conn, debrief_code=args.code)
    return debrief, 0
