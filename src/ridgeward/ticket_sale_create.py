"""Selling a ticket pass at exact cents from list to net.

Split from ``ticket_sales``, which keeps reading sales
back. A sale snapshots the product list price, applies
the channel discount under that channel's cap, and, for
partner sales, the partner commission on the amount paid,
so later price moves never rewrite a completed sale.
"""

from __future__ import annotations

from datetime import date, timedelta

from ridgeward import records, terrain_common, ticket_passes, ticket_products, timeutil, validation
from ridgeward import ticketing_common as tc
from ridgeward import vocab_ticketing as vocab
from ridgeward.errors import ValidationError
from ridgeward.store import Store
from ridgeward.ticket_sales import get_sale


def _channel_terms(
    channel: str, discount_pct: int, commission_pct: int | None, partner_name: str | None
) -> tuple[int, int, str]:
    """Discount, commission, and partner a channel sale may carry."""
    discount = validation.require_int(discount_pct, "discount_pct", minimum=0, maximum=100)
    cap = vocab.CHANNEL_DISCOUNT_CAPS[channel]
    if discount > cap:
        raise ValidationError(
            f"{channel} sales discount at most {cap} percent, got {discount}",
            code="discount_exceeds_channel_cap",
        )
    if channel == "partner":
        commission = validation.require_int(
            commission_pct, "commission_pct", minimum=0, maximum=vocab.MAX_COMMISSION_PCT
        )
        partner = validation.require_text(partner_name, "partner_name", max_length=160)
        return discount, commission, partner
    if commission_pct:
        raise ValidationError(
            f"commission only belongs on a partner sale, not {channel}",
            code="commission_not_allowed",
        )
    if partner_name and partner_name.strip():
        raise ValidationError(
            f"partner_name only belongs on a partner sale, not {channel}",
            code="partner_not_allowed",
        )
    return discount, 0, ""


def _sale_dates(
    sold_on: str | None, valid_from: str | None, birth_date: str
) -> tuple[date, date, date, int]:
    """Sale day, validity start, birth date, and age at sale.

    Validity cannot start before the sale, and the holder's
    age on the sale day must be a plausible human age.
    """
    sold = terrain_common.past_date(sold_on, "sold_on")
    starts = timeutil.parse_date(valid_from, "valid_from") if valid_from else sold
    if starts < sold:
        raise ValidationError(
            f"valid_from {timeutil.format_date(starts)} is before the sale date "
            f"{timeutil.format_date(sold)}",
            code="valid_from_before_sale",
        )
    born = timeutil.parse_date(birth_date, "birth_date")
    age = tc.age_on(born, sold)
    if age < 0 or age > vocab.MAX_AGE_YEARS:
        raise ValidationError(
            f"birth_date {birth_date} gives age {age} at sale", code="invalid_birth_date"
        )
    return sold, starts, born, age


def sell_pass(
    store: Store,
    actor: str,
    code: str,
    *,
    product_code: str,
    holder_name: str,
    birth_date: str,
    channel: str = "window",
    sold_on: str | None = None,
    valid_from: str | None = None,
    discount_pct: int = 0,
    commission_pct: int | None = None,
    partner_name: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "pass code")
    holder = validation.require_text(holder_name, "holder_name", max_length=160)
    clean_channel = validation.require_choice(channel, "channel", vocab.CHANNELS)
    discount, commission, partner = _channel_terms(
        clean_channel, discount_pct, commission_pct, partner_name
    )
    sold, starts, born, age = _sale_dates(sold_on, valid_from, birth_date)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        product = ticket_products.get_product(store.conn, product_code)
        ticket_products.require_sellable(product)
        tc.require_band_age(
            age,
            str(product["age_band"]),
            tc.num(product, "min_age"),
            int(str(product["max_age"])) if product["max_age"] is not None else None,
        )
        records.ensure_code_available(
            store.conn, "ticket_passes", clean_code, "ticket pass", "duplicate_pass_code"
        )
        ends = starts + timedelta(days=tc.num(product, "validity_days") - 1)
        points = product["points"]
        pass_pk = store.insert_stamped(
            actor,
            "create",
            "ticket_pass",
            "INSERT INTO ticket_passes(code, product_id, holder_name, birth_date, age_at_sale, "
            "valid_from, valid_until, status, points_initial, points_balance, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)",
            (
                clean_code,
                product["id"],
                holder,
                timeutil.format_date(born),
                age,
                timeutil.format_date(starts),
                timeutil.format_date(ends),
                points,
                points,
                validation.optional_text(notes, "notes"),
            ),
            {"code": clean_code, "product": product["code"], "holder": holder},
            stamp=stamp,
        )
        list_price = tc.num(product, "price_cents")
        discount_cents = tc.pct_of_cents(list_price, discount)
        paid = list_price - discount_cents
        commission_cents = tc.pct_of_cents(paid, commission)
        store.insert_stamped(
            actor,
            "create",
            "ticket_sale",
            "INSERT INTO ticket_sales(pass_id, product_id, channel, partner_name, sold_on, "
            "list_price_cents, discount_pct, discount_cents, paid_cents, commission_pct, "
            "commission_cents, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                pass_pk,
                product["id"],
                clean_channel,
                partner,
                timeutil.format_date(sold),
                list_price,
                discount,
                discount_cents,
                paid,
                commission,
                commission_cents,
                validation.optional_text(notes, "notes"),
            ),
            {"pass": clean_code, "channel": clean_channel, "paid_cents": paid},
            stamp=stamp,
        )
    sold_pass = ticket_passes.get_pass(store.conn, clean_code)
    sold_pass["sale"] = get_sale(store.conn, clean_code)
    return sold_pass
