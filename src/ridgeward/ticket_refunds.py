"""Pass refunds: the unused share, in exact cents.

A refund returns the whole amount when the pass was never used,
otherwise pro-rata by unused days or remaining points. A season
pass refunds nothing after its product refund cutoff, and no pass
refunds after its validity ends. The partner commission on the
refunded share is clawed back so net revenue stays honest. Sales
stay in ``ticket_sales``.
"""

from __future__ import annotations

from ridgeward import records, terrain_common, ticket_passes, ticket_products, timeutil, validation
from ridgeward import ticketing_common as tc
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.ticket_sales import get_sale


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
        if (
            last_accepted is not None
            and refund_day < timeutil.parse_stored_datetime(str(last_accepted)).date()
        ):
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
        store.execute_audited(
            actor,
            "refund",
            "ticket_sale",
            records.record_id(sale),
            "UPDATE ticket_passes SET status = 'refunded', updated_at = ? WHERE id = ?",
            (stamp, holder_pass["id"]),
            {
                "pass": holder_pass["code"],
                "refund_cents": refund_cents,
                "commission_clawback_cents": clawback,
                "on": timeutil.format_date(refund_day),
            },
        )
        ticket_passes.audit_status(store, actor, holder_pass, "refunded")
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
