"""Argument definitions for the wellness group."""

from __future__ import annotations

from ridgeward import handlers_wellness as h
from ridgeward import vocab_wellness
from ridgeward.parser_spec import Leaf, spec_adder

_LEAVES: tuple[Leaf, ...] = (
    (
        "checkin",
        "submit or update a daily check-in",
        h.cmd_checkin,
        "--member! --on-date --sleep-minutes!:int --fatigue!:int --soreness!:int "
        "--illness:flag --notes",
    ),
    (
        "checkin-list",
        "list check-ins",
        h.cmd_checkin_list,
        "--member --on-date --from>from_on --to>to_on --illness-only:flag --min-fatigue:int",
    ),
    ("checkin-show", "one member's check-in", h.cmd_checkin_show, "member_code --on-date"),
    (
        "checkin-history",
        "a member's check-ins over a window",
        h.cmd_checkin_history,
        "member_code --from>from_on --to>to_on",
    ),
    (
        "checkin-trends",
        "exact check-in averages over a window",
        h.cmd_checkin_trends,
        "member_code --from>from_on --to>to_on",
    ),
    (
        "checkin-missing",
        "rostered members without a check-in; exits 1",
        h.cmd_checkin_missing,
        "--on-date",
    ),
    (
        "exposure-add",
        "log field exposure",
        h.cmd_exposure_add,
        "--member! --kind!:EXPOSURE_KINDS --started-at! --ended-at! --zone --altitude-m:int "
        "--temperature-c-x10:int --notes",
    ),
    (
        "exposure-list",
        "list exposure logs",
        h.cmd_exposure_list,
        "--member --zone --kind:EXPOSURE_KINDS --from>from_on --to>to_on --min-minutes:int",
    ),
    (
        "exposure-totals",
        "exposure minutes per member and kind",
        h.cmd_exposure_totals,
        "--member --from>from_on --to>to_on",
    ),
    (
        "exposure-zones",
        "exposure minutes per zone",
        h.cmd_exposure_zones,
        "--from>from_on --to>to_on",
    ),
    (
        "flags",
        "fatigue flags with reasons; exits 1 when flagged",
        h.cmd_flags,
        "--on-date --max-hours-7d:int",
    ),
    (
        "compliance",
        "rest compliance vs rest rules; exits 1 on violations",
        h.cmd_compliance,
        "--on-date --member --violations-only:flag",
    ),
    (
        "readiness",
        "team readiness counts and members; exits 1 when any red",
        h.cmd_readiness,
        "--on-date",
    ),
    (
        "readiness-show",
        "one member's readiness detail; exits 1 when red",
        h.cmd_readiness_show,
        "member_code --on-date",
    ),
    (
        "standdown-add",
        "order a member stood down",
        h.cmd_standdown_add,
        "code --member! --ordered-by! --starts-on! --ends-on! --reason!:STANDDOWN_REASONS --notes",
    ),
    (
        "standdown-list",
        "list stand-down orders",
        h.cmd_standdown_list,
        "--member --status:STANDDOWN_STATUSES --reason:STANDDOWN_REASONS --as-of",
    ),
    ("standdown-show", "one stand-down order", h.cmd_standdown_show, "code --as-of"),
    (
        "standdown-clear",
        "clear a stand-down (lead, not the member)",
        h.cmd_standdown_clear,
        "code --cleared-by! --cleared-on",
    ),
    (
        "standdown-active",
        "stand-downs covering a date; exits 1 when any",
        h.cmd_standdown_active,
        "--on-date",
    ),
    (
        "summary",
        "wellness summary; exits 1 on flags, violations, or missing",
        h.cmd_summary,
        "--on-date --from>from_on --to>to_on",
    ),
    (
        "sleep-debt",
        "cumulative sleep debt per member; exits 1 when flagged",
        h.cmd_sleep_debt,
        "--on-date --days:int=7 --target-minutes:int=480 --flag-debt-minutes:int=600",
    ),
)

add_wellness_commands = spec_adder(
    "wellness",
    "check-ins, exposure, fatigue, readiness, stand-downs",
    _LEAVES,
    vocab_wellness,
)
