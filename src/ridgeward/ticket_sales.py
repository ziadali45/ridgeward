"""Pass sales: exact cents from list price to net.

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

from ridgeward import (
    records,
    snowmaking_common,
    ticket_passes,
    timeutil,
    validation,
)
from ridgeward import ticketing_common as tc
from ridgeward import vocab_ticketing as vocab
from ridgeward.errors import ConflictError
from ridgeward.records_core import field_tuple

_SALE_SELECT = (
    "SELECT s.*, pa.code AS pass_code, pa.holder_name AS holder_name, "
    "pa.status AS pass_status, p.code AS product_code, p.kind AS product_kind "
    "FROM ticket_sales s JOIN ticket_passes pa ON pa.id = s.pass_id "
    "JOIN ticket_products p ON p.id = s.product_id "
)
_SALE_FIELDS: tuple[str, ...] = field_tuple(
    "id pass_code holder_name pass_status product_code product_kind channel partner_name "
    "sold_on list_price_cents discount_pct discount_cents paid_cents commission_pct "
    "commission_cents refund_cents commission_clawback_cents refunded_on refund_reason notes"
)


def _sale_dict(row: records.Row) -> dict[str, object]:
    sale = records.row_dict(row, _SALE_FIELDS)
    sale["net_cents"] = (
        tc.num(sale, "paid_cents")
        - tc.num(sale, "commission_cents")
        - tc.num(sale, "refund_cents")
        + tc.num(sale, "commission_clawback_cents")
    )
    sale["refunded"] = sale["refunded_on"] is not None
    return sale


def get_sale(conn: records.Connection, pass_code: str) -> dict[str, object]:
    holder_pass = ticket_passes.get_pass(conn, pass_code)
    row = conn.execute(_SALE_SELECT + "WHERE s.pass_id = ?", (holder_pass["id"],)).fetchone()
    if row is None:
        raise ConflictError(
            f"ticket pass {holder_pass['code']} has no sale record", code="sale_missing"
        )
    return _sale_dict(row)


def list_sales(
    conn: records.Connection, *, channel: str | None = None, product_code: str | None = None,
    from_on: str | None = None, to_on: str | None = None, search: str | None = None
) -> list[dict[str, object]]:
    clean_channel = validation.optional_choice(channel, "channel", vocab.CHANNELS)
    start, end = snowmaking_common.date_range(from_on, to_on)
    product_filter = validation.require_code(product_code, "product code") if product_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _SALE_SELECT + "WHERE (? IS NULL OR s.channel = ?) AND (? IS NULL OR p.code = ?) "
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
