"""Argument definitions for the event group.

Each leaf is one data row in the shared spec language: ``--flag!``
required, ``--flag:int`` typed, ``--flag:default:CHOICES`` a default
plus a vocab_events choice tuple, ``--flag:flag`` a switch, bare
tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_events as h
from ridgeward import vocab_events
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "add",
        "draft an event: kind, zone, start and end, fee, capacity",
        h.cmd_add,
        "code --name! --kind!:EVENT_KINDS --zone! --starts-at! --ends-at! "
        "--entry-fee-cents!:int --capacity!:int --course-name "
        "--course-length-m:int --course-vertical-m:int "
        "--protest-window-minutes:int=30 --notes",
    ),
    (
        "list",
        "events with entry, result, protest, and money counts",
        h.cmd_list,
        "--status:EVENT_STATUSES --kind:EVENT_KINDS --zone --search",
    ),
    ("show", "one event with its officials", h.cmd_show, "code"),
    (
        "update",
        "correct name, fee (draft only), capacity, or notes",
        h.cmd_update,
        "code --name --entry-fee-cents:int --capacity:int --notes",
    ),
    (
        "status",
        "open, start, complete, or cancel; full is earned by capacity",
        h.cmd_status,
        "code status:EVENT_MANUAL_STATUSES --reason",
    ),
    (
        "course-set",
        "set the course while drafting; it locks once entries open",
        h.cmd_course_set,
        "code --course-name! --course-length-m!:int --course-vertical-m:int",
    ),
    (
        "official-assign",
        "assign a member official; setter and safety lead must differ",
        h.cmd_official_assign,
        "--event! --member! --role!:OFFICIAL_ROLES --notes",
    ),
    (
        "official-list",
        "event officials by event and role",
        h.cmd_official_list,
        "--event --role:OFFICIAL_ROLES",
    ),
    (
        "official-remove",
        "remove an official; the last required one locks once open",
        h.cmd_official_remove,
        "--event! --member! --role!:OFFICIAL_ROLES",
    ),
    (
        "entry-add",
        "enter a racer; exact fee, category from age and sex, waitlist when full",
        h.cmd_entry_add,
        "code --event! --entrant! --birth-date! --sex!:SEXES --bib:int "
        "--fee-paid-cents:int --entered-on --no-waitlist:flag --notes",
    ),
    (
        "entry-list",
        "entries by event, status, and category, with waitlist places",
        h.cmd_entry_list,
        "--event --status:ENTRY_STATUSES --category --search",
    ),
    ("entry-show", "one entry with its result and protests", h.cmd_entry_show, "code"),
    (
        "entry-withdraw",
        "withdraw before the start; full refund and waitlist promotion",
        h.cmd_entry_withdraw,
        "code --on --reason",
    ),
    (
        "check-in",
        "check an entered racer in, issuing or confirming their bib",
        h.cmd_check_in,
        "code --bib:int --at",
    ),
    (
        "result-record",
        "record a finish in exact milliseconds, or DNF, DQ, or DNS",
        h.cmd_result_record,
        "--entry! --outcome!:RESULT_OUTCOMES --finish-time-ms:int --at --notes",
    ),
    (
        "result-list",
        "ranked results with ties and exact gaps to the winner",
        h.cmd_result_list,
        "--event! --category --outcome:RESULT_OUTCOMES",
    ),
    (
        "podium",
        "top three ranks of every category; ties widen the podium",
        h.cmd_podium,
        "--event!",
    ),
    (
        "protest-file",
        "protest one result inside the protest window",
        h.cmd_protest_file,
        "code --entry! --filed-by! --grounds! --at --notes",
    ),
    (
        "protest-decide",
        "uphold with an audited amendment, or reject; final either way",
        h.cmd_protest_decide,
        "code --decision!:PROTEST_DECISIONS --outcome:RESULT_OUTCOMES "
        "--finish-time-ms:int --at --decision-notes",
    ),
    (
        "protest-list",
        "protests by event and status",
        h.cmd_protest_list,
        "--event --status:PROTEST_STATUSES",
    ),
    (
        "summary",
        "event counts for a day; exits 1 on protests or unresulted racers",
        h.cmd_summary,
        "--as-of",
    ),
    (
        "entries-report",
        "entries by event and category; exits 1 on a live waitlist",
        h.cmd_entries_report,
        "--event",
    ),
    (
        "results-report",
        "outcomes per event; exits 1 on unresulted racers or protests",
        h.cmd_results_report,
        "--event",
    ),
    (
        "revenue",
        "exact-cent entry revenue by event, kind, or entry day",
        h.cmd_revenue,
        "--by:event:REVENUE_GROUPINGS --from-on --to-on",
    ),
)


def add_event_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    add_spec_group(
        sub,
        name="event",
        help_text="events and competitions: entries, results, protests",
        dest="event_command",
        leaves=_LEAVES,
        vocab=vocab_events,
    )
