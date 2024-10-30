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
    commerce_capacity_gates,
    commerce_cohorts,
    commerce_cohorts_money,
    commerce_daily,
    commerce_discounts,
    commerce_exposure,
    commerce_forward,
    commerce_guest_impact,
    commerce_kids_yield,
    commerce_loyalty,
    commerce_people,
    commerce_pipeline,
    commerce_receivables,
    commerce_refund_ageing,
    commerce_retail_cover,
    commerce_revenue,
    commerce_summary,
    commerce_unused,
    commerce_yield,
    commerce_yield_banquet,
    commerce_yield_day,
    commerce_yield_parking,
)
from ridgeward import handlers_common as hc

cmd_reconciliation = hc.attention_read(commerce_revenue.reconciliation, "from_on to_on area")

cmd_refund_ageing = hc.attention_read(commerce_refund_ageing.refund_ageing, "as_of area")

cmd_discount_leakage = hc.attention_read(
    commerce_discounts.discount_leakage, "from_on to_on threshold_bps"
)

cmd_cancellation = hc.attention_read(commerce_cohorts.cancellation, "from_on to_on threshold_bps")

cmd_payment_mix = hc.attention_read(
    commerce_cohorts_money.payment_mix, "from_on to_on cash_threshold_bps"
)

cmd_daily_series = hc.attention_read(commerce_daily.daily_series, "from_on to_on")

cmd_lodge_yield = hc.attention_read(commerce_yield.lodge_yield, "from_on to_on")

cmd_banquet_conversion = hc.attention_read(
    commerce_yield_banquet.banquet_conversion, "by from_on to_on"
)

cmd_loyalty_movement = hc.attention_read(
    commerce_loyalty.loyalty_movement, "from_on to_on point_value_cents"
)

cmd_spa_yield = hc.attention_read(commerce_yield_day.spa_yield, "from_on to_on")

cmd_tour_yield = hc.attention_read(commerce_yield_day.tour_yield, "from_on to_on")

cmd_parking_yield = hc.attention_read(commerce_yield_parking.parking_yield, "from_on to_on")

cmd_dining_yield = hc.attention_read(commerce_capacity.dining_yield, "from_on to_on")

cmd_retail_stock_cover = hc.attention_read(
    commerce_retail_cover.retail_stock_cover, "from_on to_on"
)

cmd_ticket_yield = hc.attention_read(commerce_capacity_gates.ticket_yield, "by from_on to_on")

cmd_event_fill = hc.attention_read(commerce_capacity_gates.event_fill, "from_on to_on")

cmd_kids_yield = hc.attention_read(commerce_kids_yield.kids_yield, "from_on to_on")

cmd_school_yield = hc.attention_read(commerce_people.school_yield, "from_on to_on")

cmd_rental_yield = hc.attention_read(commerce_people.rental_yield, "from_on to_on")

cmd_guest_impact = hc.attention_read(commerce_guest_impact.guest_impact, "from_on to_on")

cmd_deposit_exposure = hc.attention_read(commerce_exposure.deposit_exposure, "as_of")

cmd_receivables_ageing = hc.attention_read(commerce_receivables.receivables_ageing, "as_of")

cmd_unused_value = hc.attention_read(commerce_unused.unused_value, "as_of point_value_cents")

cmd_pipeline = hc.attention_read(commerce_pipeline.pipeline, "as_of months")

cmd_lead_time = hc.attention_read(commerce_forward.lead_time, "from_on to_on")

cmd_summary = hc.attention_read(commerce_summary.summary, "as_of from_on to_on")
