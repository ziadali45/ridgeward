"""Handlers for backcountry permits and trailhead registers.

Declared as data through the shared handler factories; only the
summary, whose negative answer inspects a nested list, stays explicit.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import permits, trailheads
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_trailhead_add = hc.write(
    trailheads.create_trailhead,
    fields=(
        "code name",
        hc.ZONE,
        "capacity_parties",
        hc.NOTES,
    ),
)
cmd_trailhead_list = hc.read(trailheads.list_trailheads, fields=("status",))
cmd_trailhead_show = hc.read(trailheads.get_trailhead, positional=("code",))
cmd_trailhead_status = hc.write(trailheads.set_trailhead_status, positional=("code", "status"))
cmd_permit_issue = hc.write(
    permits.issue_permit,
    fields=(
        "code",
        ("trailhead_code", "trailhead"),
        ("leader_name", "leader"),
        "contact party_size route starts_on expected_return_at",
        ("vehicle_plate", "vehicle_plate", hc.text_or_blank),
        hc.NOTES,
    ),
)
cmd_permit_list = hc.read(permits.list_permits, fields=("status", ("trailhead_code", "trailhead")))
cmd_permit_show = hc.read(permits.get_permit, positional=("code",))
cmd_permit_advance = hc.write(permits.advance_permit, fields=("code", "status", "members_returned"))
cmd_permit_partial = hc.write(
    permits.record_partial_return,
    fields=("code", "members_returned"),
    negative=hc.always_negative,
)
cmd_permit_overdue = hc.read(permits.overdue_permits, negative=hc.rows_negative)
cmd_permit_mark_overdue = hc.write(permits.mark_overdue, negative=hc.key_negative("count"))


def cmd_permit_summary(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    summary = permits.permit_summary(store.conn)
    overdue = summary["overdue_permits"]
    return summary, 1 if isinstance(overdue, list) and overdue else 0
