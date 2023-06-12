"""Argument definitions for the wellness group."""

from __future__ import annotations

import argparse

from ridgeward import handlers_wellness, vocab_wellness


def add_wellness_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("wellness", help="check-ins, exposure, fatigue, readiness, stand-downs")
    g = group.add_subparsers(dest="wellness_command", required=True)

    def leaf(name: str, help_text: str, handler: object) -> argparse.ArgumentParser:
        parser = g.add_parser(name, help=help_text)
        parser.set_defaults(handler=handler)
        return parser

    def window(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--from", dest="from_on")
        parser.add_argument("--to", dest="to_on")

    checkin = leaf("checkin", "submit or update a daily check-in", handlers_wellness.cmd_checkin)
    checkin.add_argument("--member", required=True)
    checkin.add_argument("--on-date")
    checkin.add_argument("--sleep-minutes", type=int, required=True)
    checkin.add_argument("--fatigue", type=int, required=True)
    checkin.add_argument("--soreness", type=int, required=True)
    checkin.add_argument("--illness", action="store_true")
    checkin.add_argument("--notes")

    listing = leaf("checkin-list", "list check-ins", handlers_wellness.cmd_checkin_list)
    listing.add_argument("--member")
    listing.add_argument("--on-date")
    window(listing)
    listing.add_argument("--illness-only", action="store_true")
    listing.add_argument("--min-fatigue", type=int)

    show = leaf("checkin-show", "one member's check-in", handlers_wellness.cmd_checkin_show)
    show.add_argument("member_code")
    show.add_argument("--on-date")

    history = leaf(
        "checkin-history",
        "a member's check-ins over a window",
        handlers_wellness.cmd_checkin_history,
    )
    history.add_argument("member_code")
    window(history)

    trends = leaf(
        "checkin-trends",
        "exact check-in averages over a window",
        handlers_wellness.cmd_checkin_trends,
    )
    trends.add_argument("member_code")
    window(trends)

    missing = leaf(
        "checkin-missing",
        "rostered members without a check-in; exits 1",
        handlers_wellness.cmd_checkin_missing,
    )
    missing.add_argument("--on-date")

    exposure_add = leaf("exposure-add", "log field exposure", handlers_wellness.cmd_exposure_add)
    exposure_add.add_argument("--member", required=True)
    exposure_add.add_argument("--kind", required=True, choices=vocab_wellness.EXPOSURE_KINDS)
    exposure_add.add_argument("--started-at", required=True)
    exposure_add.add_argument("--ended-at", required=True)
    exposure_add.add_argument("--zone")
    exposure_add.add_argument("--altitude-m", type=int)
    exposure_add.add_argument("--temperature-c-x10", type=int)
    exposure_add.add_argument("--notes")

    exposure_list = leaf("exposure-list", "list exposure logs", handlers_wellness.cmd_exposure_list)
    exposure_list.add_argument("--member")
    exposure_list.add_argument("--zone")
    exposure_list.add_argument("--kind", choices=vocab_wellness.EXPOSURE_KINDS)
    window(exposure_list)
    exposure_list.add_argument("--min-minutes", type=int)

    totals = leaf(
        "exposure-totals",
        "exposure minutes per member and kind",
        handlers_wellness.cmd_exposure_totals,
    )
    totals.add_argument("--member")
    window(totals)

    zones_leaf = leaf(
        "exposure-zones", "exposure minutes per zone", handlers_wellness.cmd_exposure_zones
    )
    window(zones_leaf)

    flags = leaf(
        "flags",
        "fatigue flags with reasons; exits 1 when flagged",
        handlers_wellness.cmd_flags,
    )
    flags.add_argument("--on-date")
    flags.add_argument("--max-hours-7d", type=int)

    compliance = leaf(
        "compliance",
        "rest compliance vs rest rules; exits 1 on violations",
        handlers_wellness.cmd_compliance,
    )
    compliance.add_argument("--on-date")
    compliance.add_argument("--member")
    compliance.add_argument("--violations-only", action="store_true")

    readiness = leaf(
        "readiness",
        "team readiness counts and members; exits 1 when any red",
        handlers_wellness.cmd_readiness,
    )
    readiness.add_argument("--on-date")

    readiness_show = leaf(
        "readiness-show",
        "one member's readiness detail; exits 1 when red",
        handlers_wellness.cmd_readiness_show,
    )
    readiness_show.add_argument("member_code")
    readiness_show.add_argument("--on-date")

    standdown_add = leaf(
        "standdown-add", "order a member stood down", handlers_wellness.cmd_standdown_add
    )
    standdown_add.add_argument("code")
    standdown_add.add_argument("--member", required=True)
    standdown_add.add_argument("--ordered-by", required=True)
    standdown_add.add_argument("--starts-on", required=True)
    standdown_add.add_argument("--ends-on", required=True)
    standdown_add.add_argument("--reason", required=True, choices=vocab_wellness.STANDDOWN_REASONS)
    standdown_add.add_argument("--notes")

    standdown_list = leaf(
        "standdown-list", "list stand-down orders", handlers_wellness.cmd_standdown_list
    )
    standdown_list.add_argument("--member")
    standdown_list.add_argument("--status", choices=vocab_wellness.STANDDOWN_STATUSES)
    standdown_list.add_argument("--reason", choices=vocab_wellness.STANDDOWN_REASONS)
    standdown_list.add_argument("--as-of")

    standdown_show = leaf(
        "standdown-show", "one stand-down order", handlers_wellness.cmd_standdown_show
    )
    standdown_show.add_argument("code")
    standdown_show.add_argument("--as-of")

    standdown_clear = leaf(
        "standdown-clear",
        "clear a stand-down (lead, not the member)",
        handlers_wellness.cmd_standdown_clear,
    )
    standdown_clear.add_argument("code")
    standdown_clear.add_argument("--cleared-by", required=True)
    standdown_clear.add_argument("--cleared-on")

    standdown_active = leaf(
        "standdown-active",
        "stand-downs covering a date; exits 1 when any",
        handlers_wellness.cmd_standdown_active,
    )
    standdown_active.add_argument("--on-date")

    summary = leaf(
        "summary",
        "wellness summary; exits 1 on flags, violations, or missing",
        handlers_wellness.cmd_summary,
    )
    summary.add_argument("--on-date")
    window(summary)

    debt = leaf(
        "sleep-debt",
        "cumulative sleep debt per member; exits 1 when flagged",
        handlers_wellness.cmd_sleep_debt,
    )
    debt.add_argument("--on-date")
    debt.add_argument("--days", type=int, default=7)
    debt.add_argument("--target-minutes", type=int, default=480)
    debt.add_argument("--flag-debt-minutes", type=int, default=600)
