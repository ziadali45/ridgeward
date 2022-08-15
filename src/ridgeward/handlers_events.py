"""Handlers for event commands, declared through the shared factories.

Only the composed detail views stay explicit. Problem reports
(summary, entries, results) answer negative through their
``attention`` count; revenue and the registers answer plainly.
"""

from __future__ import annotations

import argparse

from ridgeward import (
    event_entries,
    event_officials,
    event_protests,
    event_register,
    event_reports,
    event_results,
)
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_add = hc.write(
    event_register.create_event,
    positional=("code",),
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
    event_register.update_event,
    positional=("code",),
    fields=("name entry_fee_cents capacity notes",),
)
cmd_status = hc.write(
    event_register.set_event_status, positional=("code", "status"), fields=("reason",)
)
cmd_course_set = hc.write(
    event_register.set_course,
    positional=("code",),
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
    event_entries.add_entry,
    positional=("code",),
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
    event_entries.withdraw_entry, positional=("code",), fields=("on reason",)
)
cmd_check_in = hc.write(
    event_entries.check_in, positional=("code",), fields=(("bib_number", "bib"), "at")
)
cmd_result_record = hc.write(
    event_results.record_result,
    fields=(("entry_code", "entry"), "outcome finish_time_ms at", hc.NOTES),
)
cmd_result_list = hc.read(
    event_results.list_results,
    fields=(("event_code", "event"), "category outcome"),
)
cmd_podium = hc.read(event_results.podiums, fields=(("event_code", "event"),))
cmd_protest_file = hc.write(
    event_protests.file_protest,
    positional=("code",),
    fields=(("entry_code", "entry"), "filed_by grounds at", hc.NOTES),
)
cmd_protest_decide = hc.write(
    event_protests.decide_protest,
    positional=("code",),
    fields=("decision outcome finish_time_ms at decision_notes",),
)
cmd_protest_list = hc.read(event_protests.list_protests, fields=(("event_code", "event"), "status"))
cmd_summary = hc.read(
    event_reports.summary, fields=("as_of",), negative=hc.key_negative("attention")
)
cmd_entries_report = hc.read(
    event_reports.entries_report,
    fields=(("event_code", "event"),),
    negative=hc.key_negative("attention"),
)
cmd_results_report = hc.read(
    event_reports.results_report,
    fields=(("event_code", "event"),),
    negative=hc.key_negative("attention"),
)
cmd_revenue = hc.read(event_reports.revenue, fields=("by from_on to_on",))


def cmd_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    event = event_register.get_event(store.conn, args.code)
    event["officials"] = event_officials.list_officials(store.conn, event_code=args.code)
    return event, 0


def cmd_entry_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    entry = event_entries.get_entry(store.conn, args.code)
    entry["result"] = event_results.get_result(store.conn, args.code)
    entry["protests"] = [
        protest
        for protest in event_protests.list_protests(store.conn, event_code=str(entry["event_code"]))
        if protest["entry_code"] == entry["code"]
    ]
    return entry, 0
