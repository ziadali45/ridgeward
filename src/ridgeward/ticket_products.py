"""Pass products and their blackout dates.

A product fixes what a pass is worth before anyone buys it: kind
(day, multi-day, season, or points), validity days or points, list
price in exact cents, the age band it may be sold into, and a zone
scope of every zone or one named zone. Season products also carry
the refund cutoff date after which no refund is paid. Blackout
dates are per product: a scan on a blackout date is refused even
when the pass is otherwise valid. Retiring a product stops new
sales; passes already sold keep their terms.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, zones
from ridgeward import vocab_ticketing as vocab
from ridgeward.declared_creates import updater
from ridgeward.errors import ConflictError
from ridgeward.register_lists import listing
from ridgeward.store import Store
from ridgeward.ticket_product_shape import age_bounds, kind_shape

_PRODUCT_SELECT = (
    "SELECT p.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM ticket_passes pa WHERE pa.product_id = p.id) AS passes_sold, "
    "(SELECT COUNT(*) FROM ticket_passes pa WHERE pa.product_id = p.id "
    "AND pa.status = 'active') AS active_passes, "
    "(SELECT COUNT(*) FROM ticket_blackouts b WHERE b.product_id = p.id) AS blackout_dates, "
    "(SELECT COALESCE(SUM(s.paid_cents), 0) FROM ticket_sales s "
    "WHERE s.product_id = p.id) AS paid_cents_total, "
    "(SELECT COALESCE(SUM(s.refund_cents), 0) FROM ticket_sales s "
    "WHERE s.product_id = p.id) AS refund_cents_total "
    "FROM ticket_products p LEFT JOIN zones z ON z.id = p.zone_id "
)
_PRODUCT_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code name kind validity_days points price_cents age_band min_age max_age "
    "zone_code refund_cutoff_on status passes_sold active_passes blackout_dates "
    "paid_cents_total refund_cents_total notes"
)


def _product_dict(row: records.Row) -> dict[str, object]:
    product = records.row_dict(row, _PRODUCT_FIELDS)
    product["zone_scope"] = product["zone_code"] or "all"
    return product


def get_product(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _PRODUCT_SELECT + "WHERE p.code = ?", code, "ticket product", "product_not_found"
    )
    return _product_dict(row)


def create_product(
    store: Store,
    actor: str,
    *,
    name: str,
    code: str,
    kind: str,
    price_cents: int,
    age_band: str = "adult",
    validity_days: int | None = None,
    points: int | None = None,
    min_age: int | None = None,
    max_age: int | None = None,
    zone_code: str | None = None,
    refund_cutoff_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "product code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_kind = validation.require_choice(kind, "kind", vocab.PRODUCT_KINDS)
    clean_band = validation.require_choice(age_band, "age_band", vocab.AGE_BANDS)
    price = validation.require_int(
        price_cents, "price_cents", minimum=0, maximum=vocab.MAX_PRICE_CENTS
    )
    cutoff = timeutil.parse_date(refund_cutoff_on, "refund_cutoff_on") if refund_cutoff_on else None
    validity, clean_points = kind_shape(clean_kind, validity_days, points, cutoff)
    low_age, high_age = age_bounds(clean_band, min_age, max_age)
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        records.ensure_code_available(
            store.conn, "ticket_products", clean_code, "ticket product", "duplicate_product_code"
        )
        store.insert_stamped(
            actor,
            "create",
            "ticket_product",
            "INSERT INTO ticket_products(code, name, kind, validity_days, points, price_cents, "
            "age_band, min_age, max_age, zone_id, refund_cutoff_on, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                validity,
                clean_points,
                price,
                clean_band,
                low_age,
                high_age,
                zone_pk,
                timeutil.format_date(cutoff) if cutoff else None,
                validation.optional_text(notes, "notes"),
            ),
            {"code": clean_code, "kind": clean_kind, "age_band": clean_band},
        )
    return get_product(store.conn, clean_code)


list_products = listing(
    _PRODUCT_SELECT,
    _PRODUCT_FIELDS,
    (
        ("status", "p.status", vocab.PRODUCT_STATUSES),
        ("kind", "p.kind", vocab.PRODUCT_KINDS),
        ("age_band", "p.age_band", vocab.AGE_BANDS),
        ("zone_code", "p.zone_id", lambda conn, v: zones.zone_id(conn, str(v)) if v else None),
    ),
    mapper=_product_dict,
)


update_product = updater(
    "ticket_products",
    "ticket_product",
    get_product,
    (
        ("name", validation.text("name")),
        ("price_cents", validation.bounded("price_cents", vocab.MAX_PRICE_CENTS)),
        ("status", validation.choice("status", vocab.PRODUCT_STATUSES)),
        ("notes", validation.optional("notes")),
    ),
)


def require_sellable(product: dict[str, object]) -> None:
    """A retired product sells no new passes."""
    if product["status"] != "active":
        raise ConflictError(
            f"ticket product {product['code']} is retired and cannot be sold",
            code="product_retired",
        )
