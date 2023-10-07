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

cmd_reconciliation = hc.attention_read(commerce_revenue.reconciliation, "from_on to_on area")

cmd_refund_ageing = hc.attention_read(commerce_revenue.refund_ageing, "as_of area")

cmd_discount_leakage = hc.attention_read(
    commerce_revenue.discount_leakage, "from_on to_on threshold_bps"
)

cmd_cancellation = hc.attention_read(commerce_cohorts.cancellation, "from_on to_on threshold_bps")

cmd_payment_mix = hc.attention_read(
    commerce_cohorts.payment_mix, "from_on to_on cash_threshold_bps"
)

cmd_daily_series = hc.attention_read(commerce_cohorts.daily_series, "from_on to_on")

cmd_lodge_yield = hc.attention_read(commerce_yield.lodge_yield, "from_on to_on")

cmd_banquet_conversion = hc.attention_read(commerce_yield.banquet_conversion, "by from_on to_on")

cmd_loyalty_movement = hc.attention_read(
    commerce_loyalty.loyalty_movement, "from_on to_on point_value_cents"
)

cmd_spa_yield = hc.attention_read(commerce_yield.spa_yield, "from_on to_on")

cmd_tour_yield = hc.attention_read(commerce_yield.tour_yield, "from_on to_on")

cmd_parking_yield = hc.attention_read(commerce_yield.parking_yield, "from_on to_on")

cmd_dining_yield = hc.attention_read(commerce_capacity.dining_yield, "from_on to_on")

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
