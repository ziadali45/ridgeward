"""Handlers for commerce report commands.

Commerce is read-only: no leaf mutates, so no leaf needs an
actor beyond the shared authentication every command passes.
Problem reports answer negative through their ``attention``
count -- a negative-net area, an aged refund, a short deposit
-- so the desk sees trouble in the exit code, while plain
yield and mix reports always answer plainly.
"""

from __future__ import annotations

from ridgeward import (
    commerce_capacity,
    commerce_cohorts,
    commerce_exposure,
    commerce_forward,
    commerce_loyalty,
    commerce_people,
    commerce_revenue,
    commerce_yield,
)
from ridgeward import handlers_common as hc

cmd_reconciliation = hc.read(
    commerce_revenue.reconciliation,
    fields=("from_on to_on area",),
    negative=hc.key_negative("attention"),
)

cmd_refund_ageing = hc.read(
    commerce_revenue.refund_ageing,
    fields=("as_of area",),
    negative=hc.key_negative("attention"),
)

cmd_discount_leakage = hc.read(
    commerce_revenue.discount_leakage,
    fields=("from_on to_on threshold_bps",),
    negative=hc.key_negative("attention"),
)

cmd_cancellation = hc.read(
    commerce_cohorts.cancellation,
    fields=("from_on to_on threshold_bps",),
    negative=hc.key_negative("attention"),
)

cmd_payment_mix = hc.read(
    commerce_cohorts.payment_mix,
    fields=("from_on to_on cash_threshold_bps",),
    negative=hc.key_negative("attention"),
)

cmd_daily_series = hc.read(
    commerce_cohorts.daily_series,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_lodge_yield = hc.read(
    commerce_yield.lodge_yield,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_banquet_conversion = hc.read(
    commerce_yield.banquet_conversion,
    fields=("by from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_loyalty_movement = hc.read(
    commerce_loyalty.loyalty_movement,
    fields=("from_on to_on point_value_cents",),
    negative=hc.key_negative("attention"),
)

cmd_spa_yield = hc.read(
    commerce_yield.spa_yield,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_tour_yield = hc.read(
    commerce_yield.tour_yield,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_parking_yield = hc.read(
    commerce_yield.parking_yield,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_dining_yield = hc.read(
    commerce_capacity.dining_yield,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_retail_stock_cover = hc.read(
    commerce_capacity.retail_stock_cover,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_ticket_yield = hc.read(
    commerce_capacity.ticket_yield,
    fields=("by from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_event_fill = hc.read(
    commerce_capacity.event_fill,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_kids_yield = hc.read(
    commerce_capacity.kids_yield,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_school_yield = hc.read(
    commerce_people.school_yield,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_rental_yield = hc.read(
    commerce_people.rental_yield,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_guest_impact = hc.read(
    commerce_people.guest_impact,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_deposit_exposure = hc.read(
    commerce_exposure.deposit_exposure,
    fields=("as_of",),
    negative=hc.key_negative("attention"),
)

cmd_receivables_ageing = hc.read(
    commerce_exposure.receivables_ageing,
    fields=("as_of",),
    negative=hc.key_negative("attention"),
)

cmd_unused_value = hc.read(
    commerce_exposure.unused_value,
    fields=("as_of point_value_cents",),
    negative=hc.key_negative("attention"),
)

cmd_pipeline = hc.read(
    commerce_forward.pipeline,
    fields=("as_of months",),
    negative=hc.key_negative("attention"),
)

cmd_lead_time = hc.read(
    commerce_forward.lead_time,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)

cmd_summary = hc.read(
    commerce_forward.summary,
    fields=("as_of from_on to_on",),
    negative=hc.key_negative("attention"),
)
