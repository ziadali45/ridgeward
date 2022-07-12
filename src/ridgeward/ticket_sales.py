"""Pass sales and refunds: exact cents from list price to net.

A sale snapshots the product list price, applies the channel
discount (each channel caps its percent), and, for partner sales,
the partner commission on the amount paid. Refunds return the
unused share of what was paid: the whole amount when the pass was
never used, otherwise pro-rata by unused days or remaining points,
in exact cents. A season pass refunds nothing after its product
refund cutoff, and no pass refunds after its validity ends. The
partner commission on the refunded share is clawed back so net
revenue stays honest.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import (
    records,
    snowmaking_common,
    terrain_common,
    ticket_passes,
    ticket_products,
    timeutil,
    validation,
)
from ridgeward import ticketing_common as tc
from ridgeward import vocab_ticketing as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SALE_SELECT = (
    "SELECT s.*, pa.code AS pass_code, pa.holder_name AS holder_name, "
    "pa.status AS pass_status, p.code AS product_code, p.kind AS product_kind "
    "FROM ticket_sales s JOIN ticket_passes pa ON pa.id = s.pass_id "
    "JOIN ticket_products p ON p.id = s.product_id "
)
_SALE_FIELDS_TEXT = (
    "id pass_code holder_name pass_status product_code product_kind channel partner_name "
    "sold_on list_price_cents discount_pct discount_cents paid_cents commission_pct "
    "commission_cents refund_cents commission_clawback_cents refunded_on refund_reason notes"
)
_SALE_FIELDS: tuple[str, ...] = tuple(_SALE_FIELDS_TEXT.split())


def _sale_dict(row: sqlite3.Row) -> dict[str, object]:
    sale = records.row_dict(row, _SALE_FIELDS)
    sale["net_cents"] = (
        tc.num(sale, "paid_cents")
        - tc.num(sale, "commission_cents")
        - tc.num(sale, "refund_cents")
        + tc.num(sale, "commission_clawback_cents")
    )
    sale["refunded"] = sale["refunded_on"] is not None
    return sale


def get_sale(conn: sqlite3.Connection, pass_code: str) -> dict[str, object]:
    holder_pass = ticket_passes.get_pass(conn, pass_code)
    row = conn.execute(
        _SALE_SELECT + "WHERE s.pass_id = ?", (holder_pass["id"],)
    ).fetchone()
    if row is None:
        raise ConflictError(
            f"ticket pass {holder_pass['code']} has no sale record", code="sale_missing"
        )
    return _sale_dict(row)


def list_sales(
    conn: sqlite3.Connection,
    *,
    channel: str | None = None,
    product_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_channel = validation.optional_choice(channel, "channel", vocab.CHANNELS)
    start, end = snowmaking_common.date_range(from_on, to_on)
    product_filter = (
        validation.require_code(product_code, "product code") if product_code else None
    )
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _SALE_SELECT
        + "WHERE (? IS NULL OR s.channel = ?) AND (? IS NULL OR p.code = ?) "
        "AND (? IS NULL OR s.sold_on >= ?) AND (? IS NULL OR s.sold_on <= ?) "
        "AND (? IS NULL OR pa.code LIKE ? ESCAPE '\\' "
        "OR pa.holder_name LIKE ? ESCAPE '\\' OR s.partner_name LIKE ? ESCAPE '\\') "
        "ORDER BY s.sold_on, pa.code",
        (clean_channel,) * 2
        + (product_filter,) * 2
        + (timeutil.format_date(start) if start else None,) * 2
        + (timeutil.format_date(end) if end else None,) * 2
        + (pattern,) * 4,
    ).fetchall()
    return [_sale_dict(row) for row in rows]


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
        pass_pk = store.insert_audited(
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
                stamp,
                stamp,
            ),
            {"code": clean_code, "product": product["code"], "holder": holder},
        )
        list_price = tc.num(product, "price_cents")
        discount_cents = tc.pct_of_cents(list_price, discount)
        paid = list_price - discount_cents
        commission_cents = tc.pct_of_cents(paid, commission)
        store.insert_audited(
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
                stamp,
                stamp,
            ),
            {"pass": clean_code, "channel": clean_channel, "paid_cents": paid},
        )
    sold_pass = ticket_passes.get_pass(store.conn, clean_code)
    sold_pass["sale"] = get_sale(store.conn, clean_code)
    return sold_pass


def refund_pass(
    store: Store, actor: str, code: str, *, on: str | None = None, reason: str
) -> dict[str, object]:
    clean_reason = validation.require_text(reason, "reason", max_length=200)
    refund_day = terrain_common.past_date(on, "on")
    with store.write_transaction():
        holder_pass = ticket_passes.get_pass(store.conn, code)
        sale = get_sale(store.conn, code)
        product = ticket_products.get_product(store.conn, str(holder_pass["product_code"]))
        if holder_pass["status"] == "refunded":
            raise ConflictError(
                f"ticket pass {holder_pass['code']} was already refunded",
                code="already_refunded",
            )
        if holder_pass["status"] not in ("active", "suspended"):
            raise ConflictError(
                f"a {holder_pass['status']} pass cannot be refunded",
                code="pass_not_refundable",
            )
        if refund_day < timeutil.parse_stored_date(str(sale["sold_on"])):
            raise ValidationError(
                f"refund date {timeutil.format_date(refund_day)} is before the sale date "
                f"{sale['sold_on']}",
                code="refund_before_sale",
            )
        if refund_day > timeutil.parse_stored_date(str(holder_pass["valid_until"])):
            raise ConflictError(
                f"ticket pass {holder_pass['code']} ended {holder_pass['valid_until']}; "
                "the refund window is closed",
                code="refund_window_closed",
            )
        cutoff = product["refund_cutoff_on"]
        if cutoff is not None and refund_day > timeutil.parse_stored_date(str(cutoff)):
            raise ConflictError(
                f"season refunds closed on {cutoff} for {product['code']}",
                code="refund_cutoff_passed",
            )
        last_accepted = holder_pass["last_accepted_scan_at"]
        if last_accepted is not None and refund_day < timeutil.parse_stored_datetime(
            str(last_accepted)
        ).date():
            raise ConflictError(
                f"ticket pass {holder_pass['code']} was scanned on "
                f"{str(last_accepted)[:10]}, after the refund date",
                code="refund_before_last_scan",
            )
        paid = tc.num(sale, "paid_cents")
        if holder_pass["product_kind"] == "points":
            remaining = tc.num(holder_pass, "points_balance")
            total = tc.num(holder_pass, "points_initial")
        else:
            total = tc.num(holder_pass, "validity_days")
            remaining = max(0, total - tc.num(holder_pass, "used_days"))
        refund_cents = tc.pro_rata_cents(paid, remaining, total)
        clawback = tc.pro_rata_cents(tc.num(sale, "commission_cents"), refund_cents, paid)
        stamp = timeutil.now_stamp()
        store.conn.execute(
            "UPDATE ticket_sales SET refund_cents = ?, commission_clawback_cents = ?, "
            "refunded_on = ?, refund_reason = ?, updated_at = ? WHERE id = ?",
            (
                refund_cents,
                clawback,
                timeutil.format_date(refund_day),
                clean_reason,
                stamp,
                sale["id"],
            ),
        )
        store.conn.execute(
            "UPDATE ticket_passes SET status = 'refunded', updated_at = ? WHERE id = ?",
            (stamp, holder_pass["id"]),
        )
        store.audit(
            actor,
            "refund",
            "ticket_sale",
            records.record_id(sale),
            {
                "pass": holder_pass["code"],
                "refund_cents": refund_cents,
                "commission_clawback_cents": clawback,
                "on": timeutil.format_date(refund_day),
            },
        )
        store.audit(
            actor,
            "status",
            "ticket_pass",
            records.record_id(holder_pass),
            {"code": holder_pass["code"], "from": holder_pass["status"], "to": "refunded"},
        )
    refunded = get_sale(store.conn, code)
    final_pass = ticket_passes.get_pass(store.conn, code)
    refunded["used_days"] = final_pass["used_days"]
    refunded["points_used"] = final_pass["points_used"]
    refunded["points_remaining"] = final_pass["points_balance"]
    refunded["remaining_days"] = (
        None
        if final_pass["product_kind"] == "points"
        else max(0, tc.num(final_pass, "validity_days") - tc.num(final_pass, "used_days"))
    )
    return refunded
