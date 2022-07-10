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

import sqlite3
from datetime import date

from ridgeward import records, snowmaking_common, terrain_common, timeutil, validation, zones
from ridgeward import vocab_ticketing as vocab
from ridgeward.errors import ConflictError, DuplicateError, NotFoundError, ValidationError
from ridgeward.store import Store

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
_PRODUCT_FIELDS_TEXT = (
    "id code name kind validity_days points price_cents age_band min_age max_age "
    "zone_code refund_cutoff_on status passes_sold active_passes blackout_dates "
    "paid_cents_total refund_cents_total notes"
)
_PRODUCT_FIELDS: tuple[str, ...] = tuple(_PRODUCT_FIELDS_TEXT.split())
_BLACKOUT_SELECT = (
    "SELECT b.*, p.code AS product_code FROM ticket_blackouts b "
    "JOIN ticket_products p ON p.id = b.product_id "
)
_BLACKOUT_FIELDS_TEXT = "id product_code blackout_on reason notes"
_BLACKOUT_FIELDS: tuple[str, ...] = tuple(_BLACKOUT_FIELDS_TEXT.split())


def _product_dict(row: sqlite3.Row) -> dict[str, object]:
    product = records.row_dict(row, _PRODUCT_FIELDS)
    product["zone_scope"] = product["zone_code"] or "all"
    return product


def get_product(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _PRODUCT_SELECT + "WHERE p.code = ?", code, "ticket product", "product_not_found"
    )
    return _product_dict(row)


def _kind_shape(
    kind: str, validity_days: int | None, points: int | None, cutoff: date | None
) -> tuple[int, int | None]:
    """Validity and points a kind demands, refusing the wrong shape."""
    low, high = vocab.KIND_VALIDITY_DAYS[kind]
    if kind == "day" and validity_days is None:
        validity_days = 1
    if validity_days is None:
        raise ValidationError(
            f"validity_days is required for a {kind} product", code="missing_field"
        )
    validity = validation.require_int(validity_days, "validity_days", minimum=low, maximum=high)
    if kind == "points":
        clean_points = validation.require_int(
            points, "points", minimum=1, maximum=vocab.MAX_PRODUCT_POINTS
        )
    elif points is not None:
        raise ValidationError(
            f"points only belong on a points product, not {kind}", code="points_not_allowed"
        )
    else:
        clean_points = None
    if kind == "season" and cutoff is None:
        raise ValidationError(
            "refund_cutoff_on is required for a season product", code="missing_field"
        )
    if kind != "season" and cutoff is not None:
        raise ValidationError(
            f"refund_cutoff_on only belongs on a season product, not {kind}",
            code="cutoff_not_allowed",
        )
    return validity, clean_points


def _age_bounds(band: str, min_age: int | None, max_age: int | None) -> tuple[int, int | None]:
    default_low, default_high = vocab.AGE_BAND_BOUNDS[band]
    low = validation.require_int(
        default_low if min_age is None else min_age,
        "min_age",
        minimum=0,
        maximum=vocab.MAX_AGE_YEARS,
    )
    high = (
        default_high
        if max_age is None
        else validation.require_int(max_age, "max_age", minimum=0, maximum=vocab.MAX_AGE_YEARS)
    )
    if high is not None and high < low:
        raise ValidationError(
            f"max_age {high} must not be below min_age {low}", code="invalid_age_bounds"
        )
    return low, high


def create_product(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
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
    cutoff = (
        timeutil.parse_date(refund_cutoff_on, "refund_cutoff_on") if refund_cutoff_on else None
    )
    validity, clean_points = _kind_shape(clean_kind, validity_days, points, cutoff)
    low_age, high_age = _age_bounds(clean_band, min_age, max_age)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        records.ensure_code_available(
            store.conn, "ticket_products", clean_code, "ticket product", "duplicate_product_code"
        )
        store.insert_audited(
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
                stamp,
                stamp,
            ),
            {"code": clean_code, "kind": clean_kind, "age_band": clean_band},
        )
    return get_product(store.conn, clean_code)


def list_products(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    age_band: str | None = None,
    zone_code: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.PRODUCT_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.PRODUCT_KINDS)
    clean_band = validation.optional_choice(age_band, "age_band", vocab.AGE_BANDS)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _PRODUCT_SELECT
        + "WHERE (? IS NULL OR p.status = ?) AND (? IS NULL OR p.kind = ?) "
        "AND (? IS NULL OR p.age_band = ?) AND (? IS NULL OR p.zone_id = ?) "
        "AND (? IS NULL OR p.code LIKE ? ESCAPE '\\' OR p.name LIKE ? ESCAPE '\\') "
        "ORDER BY p.code",
        (clean_status,) * 2
        + (clean_kind,) * 2
        + (clean_band,) * 2
        + (zone_pk,) * 2
        + (pattern,) * 3,
    ).fetchall()
    return [_product_dict(row) for row in rows]


def update_product(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    price_cents: int | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct a product or retire/reactivate it; sold passes keep terms."""
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = validation.require_text(name, "name", max_length=160)
    if price_cents is not None:
        updates["price_cents"] = validation.require_int(
            price_cents, "price_cents", minimum=0, maximum=vocab.MAX_PRICE_CENTS
        )
    if status is not None:
        updates["status"] = validation.require_choice(status, "status", vocab.PRODUCT_STATUSES)
    if notes is not None:
        updates["notes"] = validation.optional_text(notes, "notes")
    with store.write_transaction():
        product = get_product(store.conn, code)
        terrain_common.apply_updates(
            store,
            actor,
            table="ticket_products",
            entity="ticket_product",
            record=product,
            updates=updates,
        )
    return get_product(store.conn, code)


def require_sellable(product: dict[str, object]) -> None:
    """A retired product sells no new passes."""
    if product["status"] != "active":
        raise ConflictError(
            f"ticket product {product['code']} is retired and cannot be sold",
            code="product_retired",
        )


def _blackout_row(conn: sqlite3.Connection, product_pk: int, on: date) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        _BLACKOUT_SELECT + "WHERE b.product_id = ? AND b.blackout_on = ?",
        (product_pk, timeutil.format_date(on)),
    ).fetchone()
    return row


def is_blackout(conn: sqlite3.Connection, product_pk: int, on: date) -> bool:
    """Whether a product refuses scans on one date."""
    return _blackout_row(conn, product_pk, on) is not None


def add_blackout(
    store: Store,
    actor: str,
    *,
    product_code: str,
    blackout_on: str,
    reason: str,
    notes: str = "",
) -> dict[str, object]:
    on = timeutil.parse_date(blackout_on, "blackout_on")
    clean_reason = validation.require_text(reason, "reason", max_length=200)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        product = get_product(store.conn, product_code)
        require_sellable(product)
        product_pk = records.record_id(product)
        if _blackout_row(store.conn, product_pk, on) is not None:
            raise DuplicateError(
                f"{product['code']} already blacks out {timeutil.format_date(on)}",
                code="duplicate_blackout_date",
            )
        new_id = store.insert_audited(
            actor,
            "create",
            "ticket_blackout",
            "INSERT INTO ticket_blackouts(product_id, blackout_on, reason, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                product_pk,
                timeutil.format_date(on),
                clean_reason,
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"product": product["code"], "blackout_on": timeutil.format_date(on)},
        )
        row = store.conn.execute(_BLACKOUT_SELECT + "WHERE b.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _BLACKOUT_FIELDS)


def list_blackouts(
    conn: sqlite3.Connection,
    *,
    product_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    start, end = snowmaking_common.date_range(from_on, to_on)
    product_pk = records.record_id(get_product(conn, product_code)) if product_code else None
    rows = conn.execute(
        _BLACKOUT_SELECT
        + "WHERE (? IS NULL OR b.product_id = ?) "
        "AND (? IS NULL OR b.blackout_on >= ?) AND (? IS NULL OR b.blackout_on <= ?) "
        "ORDER BY b.blackout_on, p.code",
        (
            product_pk,
            product_pk,
            timeutil.format_date(start) if start else None,
            timeutil.format_date(start) if start else None,
            timeutil.format_date(end) if end else None,
            timeutil.format_date(end) if end else None,
        ),
    ).fetchall()
    return [records.row_dict(row, _BLACKOUT_FIELDS) for row in rows]


def remove_blackout(
    store: Store, actor: str, *, product_code: str, blackout_on: str
) -> dict[str, object]:
    on = timeutil.parse_date(blackout_on, "blackout_on")
    with store.write_transaction():
        product = get_product(store.conn, product_code)
        row = _blackout_row(store.conn, records.record_id(product), on)
        if row is None:
            raise NotFoundError(
                f"{product['code']} has no blackout on {timeutil.format_date(on)}",
                code="blackout_not_found",
            )
        removed = records.row_dict(row, _BLACKOUT_FIELDS)
        store.conn.execute("DELETE FROM ticket_blackouts WHERE id = ?", (removed["id"],))
        store.audit(
            actor,
            "remove",
            "ticket_blackout",
            records.record_id(removed),
            {"product": product["code"], "blackout_on": timeutil.format_date(on)},
        )
    removed["removed"] = True
    return removed
