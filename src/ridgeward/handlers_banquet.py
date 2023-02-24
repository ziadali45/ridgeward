"""Handlers for weddings and banquets commands.

Declared as data through the shared handler factories; only
the composed booking detail view stays explicit.
Problem reports answer negative: a summary with overdue
milestones, enquiries without a coordinator, or spaces in
maintenance, a revenue window that refunded anything, and a
pipeline holding any deposit shortfall, coordinator gap,
staffing shortfall, or overdue milestone.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    banquet_booking_changes,
    banquet_bookings,
    banquet_catering,
    banquet_coordinators,
    banquet_coordination,
    banquet_invoice,
    banquet_packages,
    banquet_payments,
    banquet_reports,
    banquet_spaces,
    banquet_staffing,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_space_add = hc.write(
    banquet_spaces.create_space,
    fields=(
        "code name kind seated_capacity standing_capacity theatre_capacity "
        "cabaret_capacity rental_cents",
        hc.NOTES,
    ),
)
cmd_space_list = hc.read(
    banquet_spaces.list_spaces, fields=("kind status layout min_capacity search",)
)
cmd_space_update = hc.write(
    banquet_spaces.update_space,
    positional="code",
    fields=(
        "name seated_capacity standing_capacity theatre_capacity "
        "cabaret_capacity rental_cents status reason notes",
    ),
)
cmd_package_add = hc.write(
    banquet_packages.create_package,
    fields=(
        "code name kind per_head_cents minimum_guests",
        ("inclusions", "inclusions", hc.split_csv),
        hc.NOTES,
    ),
)
cmd_package_list = hc.read(
    banquet_packages.list_packages, fields=("kind status inclusion search",)
)
cmd_package_update = hc.write(
    banquet_packages.update_package,
    positional="code",
    fields=(
        "name per_head_cents minimum_guests status notes",
        (
            "inclusions",
            "inclusions",
            lambda value: hc.split_csv(value) if isinstance(value, str) else None,
        ),
    ),
)
cmd_coordinator_add = hc.write(
    banquet_coordinators.create_coordinator,
    fields=(
        "code",
        ("member_code", "member"),
        ("specialties", "specialties", hc.split_csv),
        hc.NOTES,
    ),
)
cmd_coordinator_list = hc.read(
    banquet_coordinators.list_coordinators, fields=("status specialty search",)
)
cmd_coordinator_update = hc.write(
    banquet_coordinators.update_coordinator,
    positional="code",
    fields=(
        "status notes",
        (
            "specialties",
            "specialties",
            lambda value: hc.split_csv(value) if isinstance(value, str) else None,
        ),
    ),
)
cmd_booking_add = hc.write(
    banquet_bookings.create_booking,
    fields=(
        "code",
        ("space_code", "space"),
        ("package_code", "package"),
        ("client_name", "client"),
        "starts_at ends_at kind layout guests",
        ("coordinator_code", "coordinator"),
        ("contact", "contact", hc.text_or_blank),
        hc.NOTES,
    ),
)
cmd_booking_list = hc.read(
    banquet_bookings.list_bookings,
    fields=(
        ("space_code", "space"),
        ("package_code", "package"),
        ("coordinator_code", "coordinator"),
        "status kind from_on to_on search",
    ),
)
cmd_booking_update = hc.write(
    banquet_booking_changes.update_booking,
    positional="code",
    fields=(
        "guests layout",
        ("coordinator_code", "coordinator"),
        "starts_at ends_at contact notes",
    ),
)
cmd_booking_status = hc.write(
    banquet_booking_changes.set_booking_status,
    positional="code status",
    fields=("reason", ("settled_at_text", "at")),
)
cmd_deposit_add = hc.write(
    banquet_payments.add_payment,
    fields=(("booking_code", "booking"), "amount_cents kind method paid_on", hc.NOTES),
)
cmd_menu_add = hc.write(
    banquet_catering.add_menu_line,
    fields=(("booking_code", "booking"), "course name per_head_cents", hc.NOTES),
)
cmd_tasting_add = hc.write(
    banquet_catering.add_tasting,
    fields=(
        ("booking_code", "booking"),
        "scheduled_on attendees fee_cents outcome",
        hc.NOTES,
    ),
)
cmd_vendor_add = hc.write(
    banquet_coordination.add_vendor,
    fields=(
        ("booking_code", "booking"),
        "kind name fee_cents status",
        ("contact", "contact", hc.text_or_blank),
        hc.NOTES,
    ),
)
cmd_milestone_add = hc.write(
    banquet_coordination.add_milestone,
    fields=("code", ("booking_code", "booking"), "kind title due_on", hc.NOTES),
)
cmd_milestone_complete = hc.write(
    banquet_coordination.complete_milestone, positional="code", fields=("at notes",)
)
cmd_staffing_set = hc.write(
    banquet_staffing.set_staffing,
    fields=(("booking_code", "booking"), "servers bartenders chefs", hc.NOTES),
)
cmd_invoice_settle = hc.write(
    banquet_invoice.settle_invoice, positional="code", fields=("at",)
)
cmd_summary = hc.read(
    banquet_reports.summary, fields=("as_of",), negative=hc.key_negative("attention")
)
cmd_revenue = hc.read(
    banquet_reports.revenue,
    fields=(("grouping", "by"), "from_on to_on"),
    negative=hc.key_negative("refunds_total"),
)
cmd_pipeline = hc.read(
    banquet_reports.pipeline,
    fields=("from_on to_on as_of"),
    negative=hc.key_negative("attention"),
)


def cmd_booking_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    booking = banquet_bookings.get_booking(store.conn, args.code)
    booking["payments"] = banquet_payments.list_payments(store.conn, booking_code=args.code)
    booking["menu_lines"] = banquet_catering.list_menu_lines(store.conn, booking_code=args.code)
    booking["tastings"] = banquet_catering.list_tastings(store.conn, booking_code=args.code)
    booking["vendors"] = banquet_coordination.list_vendors(store.conn, booking_code=args.code)
    booking["milestones"] = banquet_coordination.list_milestones(
        store.conn, booking_code=args.code
    )
    booking["staffing"] = banquet_staffing.get_staffing(store.conn, booking_code=args.code)
    booking["invoice"] = banquet_invoice.get_invoice(store.conn, booking_code=args.code)
    return booking, 0
