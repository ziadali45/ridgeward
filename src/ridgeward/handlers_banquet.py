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

from ridgeward import (
    banquet_booking_changes,
    banquet_booking_status,
    banquet_bookings,
    banquet_catering,
    banquet_coordination,
    banquet_coordinators,
    banquet_invoice,
    banquet_packages,
    banquet_payments,
    banquet_pipeline,
    banquet_reports,
    banquet_spaces,
    banquet_staffing,
    banquet_tastings,
    banquet_vendors,
)
from ridgeward import handlers_common as hc

cmd_space_add = hc.write(
    banquet_spaces.create_space,
    "code name kind seated_capacity standing_capacity theatre_capacity "
    "cabaret_capacity rental_cents",
    hc.NOTES,
)
cmd_space_list = hc.read(banquet_spaces.list_spaces, "kind status layout min_capacity search")
cmd_space_update = hc.write(
    banquet_spaces.update_space,
    "name seated_capacity standing_capacity theatre_capacity "
    "cabaret_capacity rental_cents status reason notes",
    positional="code",
)
cmd_package_add = hc.write(
    banquet_packages.create_package,
    "code name kind per_head_cents minimum_guests",
    ("inclusions", "inclusions", hc.split_csv),
    hc.NOTES,
)
cmd_package_list = hc.read(banquet_packages.list_packages, "kind status inclusion search")
cmd_package_update = hc.write(
    banquet_packages.update_package,
    "name per_head_cents minimum_guests status notes",
    (
        "inclusions",
        "inclusions",
        lambda value: hc.split_csv(value) if isinstance(value, str) else None,
    ),
    positional="code",
)
cmd_coordinator_add = hc.write(
    banquet_coordinators.create_coordinator,
    "code",
    ("member_code", "member"),
    ("specialties", "specialties", hc.split_csv),
    hc.NOTES,
)
cmd_coordinator_list = hc.read(banquet_coordinators.list_coordinators, "status specialty search")
cmd_coordinator_update = hc.write(
    banquet_coordinators.update_coordinator,
    "status notes",
    (
        "specialties",
        "specialties",
        lambda value: hc.split_csv(value) if isinstance(value, str) else None,
    ),
    positional="code",
)
cmd_booking_add = hc.write(
    banquet_bookings.create_booking,
    "code",
    ("space_code", "space"),
    ("package_code", "package"),
    ("client_name", "client"),
    "starts_at ends_at kind layout guests",
    ("coordinator_code", "coordinator"),
    hc.blank("contact"),
    hc.NOTES,
)
cmd_booking_list = hc.read(
    banquet_bookings.list_bookings,
    ("space_code", "space"),
    ("package_code", "package"),
    ("coordinator_code", "coordinator"),
    "status kind from_on to_on search",
)
cmd_booking_update = hc.write(
    banquet_booking_changes.update_booking,
    "guests layout",
    ("coordinator_code", "coordinator"),
    "starts_at ends_at contact notes",
    positional="code",
)
cmd_booking_status = hc.write(
    banquet_booking_status.set_booking_status,
    "reason",
    ("settled_at_text", "at"),
    positional="code status",
)
cmd_deposit_add = hc.write(
    banquet_payments.add_payment,
    ("booking_code", "booking"),
    "amount_cents kind method paid_on",
    hc.NOTES,
)
cmd_menu_add = hc.write(
    banquet_catering.add_menu_line,
    ("booking_code", "booking"),
    "course name per_head_cents",
    hc.NOTES,
)
cmd_tasting_add = hc.write(
    banquet_tastings.add_tasting,
    ("booking_code", "booking"),
    "scheduled_on attendees fee_cents outcome",
    hc.NOTES,
)
cmd_vendor_add = hc.write(
    banquet_vendors.add_vendor,
    ("booking_code", "booking"),
    "kind name fee_cents status",
    hc.blank("contact"),
    hc.NOTES,
)
cmd_milestone_add = hc.write(
    banquet_coordination.add_milestone,
    "code",
    ("booking_code", "booking"),
    "kind title due_on",
    hc.NOTES,
)
cmd_milestone_complete = hc.write(
    banquet_coordination.complete_milestone,
    "at notes",
    positional="code",
)
cmd_staffing_set = hc.write(
    banquet_staffing.set_staffing,
    ("booking_code", "booking"),
    "servers bartenders chefs",
    hc.NOTES,
)
cmd_invoice_settle = hc.write(banquet_invoice.settle_invoice, "at", positional="code")
cmd_summary = hc.attention_read(banquet_reports.summary, "as_of")
cmd_revenue = hc.read(
    banquet_reports.revenue,
    ("grouping", "by"),
    "from_on to_on",
    negative=hc.key_negative("refunds_total"),
)
cmd_pipeline = hc.attention_read(banquet_pipeline.pipeline, "from_on to_on as_of")


cmd_booking_show = hc.detail(
    banquet_bookings.get_booking,
    ("payments", banquet_payments.list_payments, "booking_code"),
    ("menu_lines", banquet_catering.list_menu_lines, "booking_code"),
    ("tastings", banquet_tastings.list_tastings, "booking_code"),
    ("vendors", banquet_vendors.list_vendors, "booking_code"),
    ("milestones", banquet_coordination.list_milestones, "booking_code"),
    ("staffing", banquet_staffing.get_staffing, "booking_code"),
    ("invoice", banquet_invoice.get_invoice, "booking_code"),
)
