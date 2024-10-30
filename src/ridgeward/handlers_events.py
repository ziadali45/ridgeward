"""Handlers for event commands, declared through the shared factories.

Only the composed detail views stay explicit. Problem reports
(summary, entries, results) answer negative through their
``attention`` count; revenue and the registers answer plainly.
"""

from __future__ import annotations

import argparse

from ridgeward import (
    event_checkin,
    event_entries,
    event_entry_create,
    event_lifecycle,
    event_officials,
    event_protest_decide,
    event_protests,
    event_register,
    event_report_results,
    event_reports,
    event_result_lists,
    event_results,
    event_updates,
)
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_add = hc.write(
    event_register.create_event,
    positional="code",
    fields=(
        "name kind",
        hc.ZONE,
        "starts_at ends_at entry_fee_cents capacity course_name "
        "course_length_m course_vertical_m protest_window_minutes",
        hc.NOTES,
    ),
)
cmd_list = hc.read(event_register.list_events, fields=("status kind", hc.ZONE, "search"))
cmd_update = hc.write(
    event_updates.update_event,
    positional="code",
    fields=("name entry_fee_cents capacity notes",),
)
cmd_status = hc.write(
    event_lifecycle.set_event_status, positional="code status", fields=("reason",)
)
cmd_course_set = hc.write(
    event_lifecycle.set_course,
    positional="code",
    fields=("course_name course_length_m course_vertical_m",),
)
cmd_official_assign = hc.write(
    event_officials.assign_official,
    fields=(("event_code", "event"), ("member_code", "member"), "role", hc.NOTES),
)
cmd_official_list = hc.read(
    event_officials.list_officials, fields=(("event_code", "event"), "role")
)
cmd_official_remove = hc.write(
    event_officials.remove_official,
    fields=(("event_code", "event"), ("member_code", "member"), "role"),
)
cmd_entry_add = hc.write(
    event_entry_create.add_entry,
    positional="code",
    fields=(
        ("event_code", "event"),
        ("entrant_name", "entrant"),
        "birth_date sex",
        ("bib_number", "bib"),
        "fee_paid_cents entered_on no_waitlist",
        hc.NOTES,
    ),
)
cmd_entry_list = hc.read(
    event_entries.list_entries,
    fields=(("event_code", "event"), "status category search"),
)
cmd_entry_withdraw = hc.write(
    event_checkin.withdraw_entry, positional="code", fields=("on reason",)
)
cmd_check_in = hc.write(
    event_checkin.check_in, positional="code", fields=(("bib_number", "bib"), "at")
)
cmd_result_record = hc.write(
    event_results.record_result,
    fields=(("entry_code", "entry"), "outcome finish_time_ms at", hc.NOTES),
)
cmd_result_list = hc.read(
    event_result_lists.list_results,
    fields=(("event_code", "event"), "category outcome"),
)
cmd_podium = hc.read(event_result_lists.podiums, fields=(("event_code", "event"),))
cmd_protest_file = hc.write(
    event_protests.file_protest,
    positional="code",
    fields=(("entry_code", "entry"), "filed_by grounds at", hc.NOTES),
)
cmd_protest_decide = hc.write(
    event_protest_decide.decide_protest,
    positional="code",
    fields=("decision outcome finish_time_ms at decision_notes",),
)
cmd_protest_list = hc.read(event_protests.list_protests, fields=(("event_code", "event"), "status"))
cmd_summary = hc.attention_read(event_reports.summary, "as_of")
cmd_entries_report = hc.attention_read(event_reports.entries_report, ("event_code", "event"))
cmd_results_report = hc.attention_read(event_report_results.results_report, ("event_code", "event"))
cmd_revenue = hc.read(event_reports.revenue, fields=("by from_on to_on",))


cmd_show = hc.detail(
    event_register.get_event,
    ("officials", event_officials.list_officials, "event_code"),
)


def cmd_entry_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    entry = event_entries.get_entry(store.conn, args.code)
    entry["result"] = event_results.get_result(store.conn, args.code)
    entry["protests"] = [
        protest
        for protest in event_protests.list_protests(store.conn, event_code=str(entry["event_code"]))
        if protest["entry_code"] == entry["code"]
    ]
    return entry, 0
