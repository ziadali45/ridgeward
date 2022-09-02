"""Dining menus and the items on them.

A menu belongs to one venue and carries a service window in exact
minutes after midnight, defaulting per service (lunch 11:00-15:30)
and overridable when a kitchen keeps different hours. Items carry
an exact-cent price, allergen and dietary sets stored in vocabulary
order, a prep time, and availability: an 86'd item stays on the
menu record but cannot be ordered, and 86-ing the last available
item of an open venue is refused. Repricing never rewrites tab
lines already sold, because lines snapshot the charged price.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward import vocab_dining as vocab
from ridgeward.dining_venues import get_venue
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_MENU_SELECT = (
    "SELECT m.*, v.code AS venue_code, "
    "(SELECT COUNT(*) FROM dining_items i WHERE i.menu_id = m.id) AS items_count, "
    "(SELECT COUNT(*) FROM dining_items i WHERE i.menu_id = m.id "
    "AND i.available = 1) AS available_items, "
    "(SELECT COALESCE(MIN(i.price_cents), 0) FROM dining_items i "
    "WHERE i.menu_id = m.id) AS cheapest_cents, "
    "(SELECT COALESCE(MAX(i.price_cents), 0) FROM dining_items i "
    "WHERE i.menu_id = m.id) AS priciest_cents "
    "FROM dining_menus m JOIN dining_venues v ON v.id = m.venue_id "
)
_MENU_FIELDS_TEXT = (
    "id code venue_code name service starts_minute ends_minute "
    "items_count available_items cheapest_cents priciest_cents notes"
)
_MENU_FIELDS: tuple[str, ...] = tuple(_MENU_FIELDS_TEXT.split())
_ITEM_SELECT = (
    "SELECT i.*, m.code AS menu_code, m.service AS service, "
    "v.code AS venue_code FROM dining_items i "
    "JOIN dining_menus m ON m.id = i.menu_id "
    "JOIN dining_venues v ON v.id = m.venue_id "
)
_ITEM_FIELDS_TEXT = (
    "id code menu_code venue_code service name category price_cents prep_minutes notes"
)
_ITEM_FIELDS: tuple[str, ...] = tuple(_ITEM_FIELDS_TEXT.split())
# Default service windows in minutes after midnight: breakfast
# 07:00-11:00, lunch 11:00-15:30, dinner 17:00-22:00, bar
# 11:00-23:00, all day 07:00-22:00. A menu may state its own.
_SERVICE_WINDOWS: dict[str, tuple[int, int]] = {
    "breakfast": (420, 660),
    "lunch": (660, 930),
    "dinner": (1020, 1320),
    "bar": (660, 1380),
    "all_day": (420, 1320),
}


def get_menu(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _MENU_SELECT + "WHERE m.code = ?", code, "dining menu", "menu_not_found"
    )
    menu = records.row_dict(row, _MENU_FIELDS)
    menu["window_minutes"] = dc.num(menu, "ends_minute") - dc.num(menu, "starts_minute")
    return menu


def _item_dict(row: sqlite3.Row) -> dict[str, object]:
    item = records.row_dict(row, _ITEM_FIELDS)
    item["allergens"] = dc.stored_list(row["allergens"])
    item["dietary"] = dc.stored_list(row["dietary"])
    item["available"] = bool(row["available"])
    return item


def get_item(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _ITEM_SELECT + "WHERE i.code = ?", code, "menu item", "item_not_found"
    )
    return _item_dict(row)


def create_menu(
    store: Store,
    actor: str,
    *,
    code: str,
    venue_code: str,
    name: str,
    service: str,
    starts_minute: int | None = None,
    ends_minute: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "menu code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_service = validation.require_choice(service, "service", vocab.MENU_SERVICES)
    default_start, default_end = _SERVICE_WINDOWS[clean_service]
    start = validation.require_int(
        default_start if starts_minute is None else starts_minute,
        "starts_minute",
        minimum=0,
        maximum=vocab.MAX_MINUTE_OF_DAY,
    )
    end = validation.require_int(
        default_end if ends_minute is None else ends_minute,
        "ends_minute",
        minimum=0,
        maximum=vocab.MAX_MINUTE_OF_DAY,
    )
    if end <= start:
        raise ValidationError(
            f"menu window {start}-{end} ends before it starts", code="invalid_menu_window"
        )
    with store.write_transaction():
        venue = get_venue(store.conn, venue_code)
        records.ensure_code_available(
            store.conn, "dining_menus", clean_code, "dining menu", "duplicate_menu_code"
        )
        store.insert_register(
            actor,
            "dining_menu",
            "INSERT INTO dining_menus(code, venue_id, name, service, starts_minute, "
            "ends_minute, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                records.record_id(venue),
                clean_name,
                clean_service,
                start,
                end,
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_menu(store.conn, clean_code)


def list_menus(
    conn: sqlite3.Connection,
    *,
    venue_code: str | None = None,
    service: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_service = validation.optional_choice(service, "service", vocab.MENU_SERVICES)
    venue_pk = records.record_id(get_venue(conn, venue_code)) if venue_code else None
    rows = records.filtered_rows(
        conn,
        _MENU_SELECT,
        _MENU_FIELDS,
        (("m.venue_id", venue_pk), ("m.service", clean_service)),
        search_pattern=validation.search_pattern(search),
        search_columns=("m.code", "m.name"),
        order_by="m.code",
    )
    for menu in rows:
        menu["window_minutes"] = dc.num(menu, "ends_minute") - dc.num(menu, "starts_minute")
    return rows


def create_item(
    store: Store,
    actor: str,
    *,
    code: str,
    menu_code: str,
    name: str,
    category: str,
    price_cents: int,
    allergens: tuple[str, ...] = (),
    dietary: tuple[str, ...] = (),
    prep_minutes: int = 0,
    unavailable: bool = False,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "item code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_category = validation.require_choice(category, "category", vocab.ITEM_CATEGORIES)
    price = validation.require_int(
        price_cents, "price_cents", minimum=0, maximum=vocab.MAX_ITEM_PRICE_CENTS
    )
    prep = validation.require_int(
        prep_minutes, "prep_minutes", minimum=0, maximum=vocab.MAX_PREP_MINUTES
    )
    stored_allergens = dc.clean_set(allergens, "allergens", vocab.ALLERGENS)
    stored_dietary = dc.clean_set(dietary, "dietary", vocab.DIETARY_FLAGS)
    with store.write_transaction():
        menu = get_menu(store.conn, menu_code)
        records.ensure_code_available(
            store.conn, "dining_items", clean_code, "menu item", "duplicate_item_code"
        )
        store.insert_register(
            actor,
            "dining_item",
            "INSERT INTO dining_items(code, menu_id, name, category, price_cents, "
            "allergens, dietary, available, prep_minutes, notes, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                records.record_id(menu),
                clean_name,
                clean_category,
                price,
                stored_allergens,
                stored_dietary,
                0 if unavailable else 1,
                prep,
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_item(store.conn, clean_code)


def list_items(
    conn: sqlite3.Connection,
    *,
    venue_code: str | None = None,
    menu_code: str | None = None,
    category: str | None = None,
    dietary: str | None = None,
    exclude_allergen: str | None = None,
    available_only: bool = False,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_category = validation.optional_choice(category, "category", vocab.ITEM_CATEGORIES)
    clean_dietary = validation.optional_choice(dietary, "dietary", vocab.DIETARY_FLAGS)
    clean_excluded = validation.optional_choice(
        exclude_allergen, "exclude_allergen", vocab.ALLERGENS
    )
    venue_pk = records.record_id(get_venue(conn, venue_code)) if venue_code else None
    menu_pk = records.record_id(get_menu(conn, menu_code)) if menu_code else None
    pattern = validation.search_pattern(search)
    dietary_like = f"%,{clean_dietary},%" if clean_dietary else None
    allergen_like = f"%,{clean_excluded},%" if clean_excluded else None
    rows = conn.execute(
        _ITEM_SELECT + "WHERE (? IS NULL OR v.id = ?) AND (? IS NULL OR m.id = ?) "
        "AND (? IS NULL OR i.category = ?) "
        "AND (? IS NULL OR ',' || i.dietary || ',' LIKE ?) "
        "AND (? IS NULL OR ',' || i.allergens || ',' NOT LIKE ?) "
        "AND (? = 0 OR i.available = 1) "
        "AND (? IS NULL OR i.code LIKE ? ESCAPE '\\' OR i.name LIKE ? ESCAPE '\\') "
        "ORDER BY v.code, m.code, i.category, i.code",
        (
            venue_pk,
            venue_pk,
            menu_pk,
            menu_pk,
            clean_category,
            clean_category,
            dietary_like,
            dietary_like,
            allergen_like,
            allergen_like,
            1 if available_only else 0,
            pattern,
            pattern,
            pattern,
        ),
    ).fetchall()
    return [_item_dict(row) for row in rows]


def update_item(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    category: str | None = None,
    price_cents: int | None = None,
    prep_minutes: int | None = None,
    allergens: tuple[str, ...] = (),
    dietary: tuple[str, ...] = (),
    available: bool = False,
    unavailable: bool = False,
    notes: str | None = None,
) -> dict[str, object]:
    """Reprice, recategorise, or 86 an item; sold lines keep prices.

    An empty allergen or dietary tuple means "leave the set alone"
    (the CLI cannot spell an empty set), while a stated set replaces
    the stored one whole. 86-ing the last available item of an open
    venue is refused: close the venue first, or put something else
    on before taking the last dish off.
    """
    if available and unavailable:
        raise ValidationError(
            "pass only one of --available and --unavailable", code="conflicting_flags"
        )
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = validation.require_text(name, "name", max_length=160)
    if category is not None:
        updates["category"] = validation.require_choice(category, "category", vocab.ITEM_CATEGORIES)
    if price_cents is not None:
        updates["price_cents"] = validation.require_int(
            price_cents, "price_cents", minimum=0, maximum=vocab.MAX_ITEM_PRICE_CENTS
        )
    if prep_minutes is not None:
        updates["prep_minutes"] = validation.require_int(
            prep_minutes, "prep_minutes", minimum=0, maximum=vocab.MAX_PREP_MINUTES
        )
    if allergens:
        updates["allergens"] = dc.clean_set(allergens, "allergens", vocab.ALLERGENS)
    if dietary:
        updates["dietary"] = dc.clean_set(dietary, "dietary", vocab.DIETARY_FLAGS)
    if notes is not None:
        updates["notes"] = validation.optional_text(notes, "notes")
    with store.write_transaction():
        item = get_item(store.conn, code)
        if available or unavailable:
            desired = 1 if available else 0
            if desired == 0 and item["available"]:
                venue = get_venue(store.conn, str(item["venue_code"]))
                if venue["status"] == "open" and dc.num(venue, "available_items") <= 1:
                    raise ConflictError(
                        f"item {item['code']} is the last available item at open "
                        f"venue {venue['code']}",
                        code="venue_last_available_item",
                    )
            updates["available"] = desired
        # apply_updates compares against the record dict, whose
        # allergen/dietary values are lists; compare stored forms by
        # handing it the raw row values for those two keys.
        comparable = dict(item)
        row = store.conn.execute(
            "SELECT allergens, dietary, available FROM dining_items WHERE id = ?",
            (item["id"],),
        ).fetchone()
        comparable["allergens"] = str(row["allergens"])
        comparable["dietary"] = str(row["dietary"])
        comparable["available"] = int(row["available"])
        dc.apply_updates(
            store,
            actor,
            table="dining_items",
            entity="dining_item",
            record=comparable,
            updates=updates,
        )
    return get_item(store.conn, code)
