"""Retail suppliers: the register purchase orders raise against.

Split from ``retail_orders``, which keeps purchase orders
and their lines. A supplier carries its lead time and
earned order counts; orders refuse a supplier that is not
active, so the register stands on its own.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.store import Store
from ridgeward.vocab_retail import MAX_LEAD_DAYS, SUPPLIER_STATUSES

_SUPPLIER_SELECT = (
    "SELECT u.*, "
    "(SELECT COUNT(*) FROM retail_purchase_orders o WHERE o.supplier_id = u.id) "
    "AS orders_count, "
    "(SELECT COUNT(*) FROM retail_purchase_orders o WHERE o.supplier_id = u.id "
    "AND o.status != 'received') AS open_orders "
    "FROM retail_suppliers u "
)

_SUPPLIER_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code name contact lead_days status orders_count open_orders notes"
)

get_supplier = records.code_getter(
    _SUPPLIER_SELECT + "WHERE u.code = ?", _SUPPLIER_FIELDS, "retail supplier", "supplier_not_found"
)

def create_supplier(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    contact: str = "",
    lead_days: int = 7,
    status: str = "active",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "supplier code")
    with store.write_transaction():
        dc.create_coded(
            store,
            actor,
            "retail_suppliers",
            "retail_supplier",
            "retail supplier",
            "duplicate_supplier_code",
            clean_code,
            columns="code name contact lead_days status notes",
            values=(
                clean_code,
                dc.clean_name(name),
                validation.optional_text(contact, "contact", max_length=200),
                validation.require_int(lead_days, "lead_days", minimum=0, maximum=MAX_LEAD_DAYS),
                validation.require_choice(status, "status", SUPPLIER_STATUSES),
                dc.clean_notes(notes),
            ),
        )
    return get_supplier(store.conn, clean_code)
