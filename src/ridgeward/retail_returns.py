"""Retail return register reads: one return, or a sale's returns.

Creation lives in ``retail_return_create``: the window check,
exact-cent refund allocation, restock or shrinkage, and any
exchange netting happen there in one transaction. This module
only states what a return row looks like when read back, with
its sale, product, and exchange product named by code.
"""

from __future__ import annotations

from ridgeward import records

_RETURN_SELECT = (
    "SELECT r.*, v.code AS sale_code, p.code AS product_code, "
    "x.code AS exchange_product_code FROM retail_returns r "
    "JOIN retail_sales v ON v.id = r.sale_id "
    "JOIN retail_products p ON p.id = r.product_id "
    "LEFT JOIN retail_products x ON x.id = r.exchange_product_id "
)
_RETURN_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code sale_code product_code quantity condition refund_cents "
    "exchange_product_code exchange_quantity exchange_cents net_cents "
    "method reason returned_at notes"
)

get_return = records.code_getter(
    _RETURN_SELECT + "WHERE r.code = ?", _RETURN_FIELDS, "retail return", "return_not_found"
)


def list_returns(conn: records.Connection, sale_pk: int) -> list[dict[str, object]]:
    """One sale's returns and exchanges, oldest first."""
    rows = conn.execute(_RETURN_SELECT + "WHERE r.sale_id = ? ORDER BY r.id", (sale_pk,)).fetchall()
    return [records.row_dict(row, _RETURN_FIELDS) for row in rows]
