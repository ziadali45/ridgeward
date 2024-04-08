"""Dining menu items: pricing, allergens, and availability.

Split from ``dining_menus``: the items on a menu, with exact-cent
prices, allergen and dietary sets, and the last-available-item
guard. Menus and their service windows stay in ``dining_menus``.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.declared_creates import creator, updater
from ridgeward.dining_menus import get_menu
from ridgeward.dining_venues import get_venue
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.vocab_dining import (
    ALLERGENS,
    DIETARY_FLAGS,
    ITEM_CATEGORIES,
    MAX_ITEM_PRICE_CENTS,
    MAX_PREP_MINUTES,
)

_ITEM_SELECT = (
    "SELECT i.*, m.code AS menu_code, m.service AS service, "
    "v.code AS venue_code FROM dining_items i "
    "JOIN dining_menus m ON m.id = i.menu_id "
    "JOIN dining_venues v ON v.id = m.venue_id "
)


_ITEM_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code menu_code venue_code service name category price_cents prep_minutes notes"
)


def _item_dict(row: records.Row) -> dict[str, object]:
    item = records.row_dict(row, _ITEM_FIELDS)
    item["allergens"] = dc.stored_list(row["allergens"])
    item["dietary"] = dc.stored_list(row["dietary"])
    item["available"] = bool(row["available"])
    return item


get_item = dc.mapped_getter(
    _ITEM_SELECT + "WHERE i.code = ?", "menu item", "item_not_found", _item_dict
)


def _item_prepare(store: Store, cleaned: dict[str, object]) -> None:
    cleaned["menu_id"] = records.record_id(get_menu(store.conn, str(cleaned["menu_code"])))
    cleaned["available"] = 0 if cleaned["unavailable"] else 1


create_item = creator(
    "dining_items",
    "dining_item",
    "menu item",
    "duplicate_item_code",
    get_item,
    (
        ("code", validation.code_field("item code")),
        ("name", dc.clean_name),
        ("category", validation.choice("category", ITEM_CATEGORIES)),
        ("price_cents", validation.bounded("price_cents", MAX_ITEM_PRICE_CENTS)),
        ("prep_minutes", validation.bounded("prep_minutes", MAX_PREP_MINUTES), 0),
        ("allergens", ALLERGENS, ()),
        ("dietary", DIETARY_FLAGS, ()),
        ("menu_code", None),
        ("unavailable", None, False),
        ("notes", dc.clean_notes, ""),
    ),
    "code menu_id name category price_cents allergens dietary available prep_minutes notes",
    prepare=_item_prepare,
)


def list_items(
    conn: records.Connection,
    *,
    venue_code: str | None = None,
    menu_code: str | None = None,
    category: str | None = None,
    dietary: str | None = None,
    exclude_allergen: str | None = None,
    available_only: bool = False,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_category = validation.optional_choice(category, "category", ITEM_CATEGORIES)
    clean_dietary = validation.optional_choice(dietary, "dietary", DIETARY_FLAGS)
    clean_excluded = validation.optional_choice(exclude_allergen, "exclude_allergen", ALLERGENS)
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


def _item_precheck(kw: dict[str, object]) -> None:
    if kw.get("available") and kw.get("unavailable"):
        raise ValidationError(
            "pass only one of --available and --unavailable", code="conflicting_flags"
        )


def _item_guard(
    store: Store, item: dict[str, object], updates: dict[str, object], kw: dict[str, object]
) -> None:
    if kw.get("available") or kw.get("unavailable"):
        desired = 1 if kw.get("available") else 0
        if desired == 0 and item["available"]:
            venue = get_venue(store.conn, str(item["venue_code"]))
            if venue["status"] == "open" and dc.num(venue, "available_items") <= 1:
                raise ConflictError(
                    f"item {item['code']} is the last available item at open venue {venue['code']}",
                    code="venue_last_available_item",
                )
        updates["available"] = desired


def _item_transform(store: Store, item: dict[str, object]) -> dict[str, object]:
    # apply_updates compares against the record dict, whose
    # allergen/dietary values are lists; compare stored forms.
    comparable = dict(item)
    row = store.conn.execute(
        "SELECT allergens, dietary, available FROM dining_items WHERE id = ?",
        (item["id"],),
    ).fetchone()
    comparable["allergens"] = str(row["allergens"])
    comparable["dietary"] = str(row["dietary"])
    comparable["available"] = int(row["available"])
    return comparable


update_item = updater(
    "dining_items",
    "dining_item",
    get_item,
    (
        ("name", dc.clean_name),
        ("category", validation.choice("category", ITEM_CATEGORIES)),
        ("price_cents", validation.bounded("price_cents", MAX_ITEM_PRICE_CENTS)),
        ("prep_minutes", validation.bounded("prep_minutes", MAX_PREP_MINUTES)),
        ("notes", dc.clean_notes),
    ),
    set_fields=(("allergens", ALLERGENS), ("dietary", DIETARY_FLAGS)),
    nonempty_sets=True,
    precheck=_item_precheck,
    guard=_item_guard,
    transform=_item_transform,
    extra_defaults={"available": False, "unavailable": False, "allergens": (), "dietary": ()},
)
