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

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.declared_creates import creator, parent_prepare
from ridgeward.dining_venues import get_venue
from ridgeward.errors import ValidationError
from ridgeward.register_lists import listing
from ridgeward.vocab_dining import (
    MAX_MINUTE_OF_DAY,
    MENU_SERVICES,
)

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
_MENU_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code venue_code name service starts_minute ends_minute "
    "items_count available_items cheapest_cents priciest_cents notes"
)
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


def _menu_dict(row: records.Row) -> dict[str, object]:
    menu = records.row_dict(row, _MENU_FIELDS)
    menu["window_minutes"] = dc.num(menu, "ends_minute") - dc.num(menu, "starts_minute")
    return menu


get_menu = dc.mapped_getter(
    _MENU_SELECT + "WHERE m.code = ?", "dining menu", "menu_not_found", _menu_dict
)


def _menu_midcheck(cleaned: dict[str, object]) -> None:
    default_start, default_end = _SERVICE_WINDOWS[str(cleaned["service"])]
    start = validation.require_int(
        default_start if cleaned["starts_minute"] is None else int(str(cleaned["starts_minute"])),
        "starts_minute",
        minimum=0,
        maximum=MAX_MINUTE_OF_DAY,
    )
    end = validation.require_int(
        default_end if cleaned["ends_minute"] is None else int(str(cleaned["ends_minute"])),
        "ends_minute",
        minimum=0,
        maximum=MAX_MINUTE_OF_DAY,
    )
    if end <= start:
        raise ValidationError(
            f"menu window {start}-{end} ends before it starts", code="invalid_menu_window"
        )
    cleaned["starts_minute"] = start
    cleaned["ends_minute"] = end


create_menu = creator(
    "dining_menus",
    "dining_menu",
    "dining menu",
    "duplicate_menu_code",
    get_menu,
    (
        ("code", validation.code_field("menu code")),
        ("name", dc.clean_name),
        ("service", validation.choice("service", MENU_SERVICES)),
        ("starts_minute", None, None),
        ("ends_minute", None, None),
        ("venue_code", None),
        ("notes", dc.clean_notes, ""),
    ),
    "code venue_id name service starts_minute ends_minute notes",
    midcheck=("ends_minute", _menu_midcheck),
    prepare=parent_prepare(get_venue, "venue_code", "venue_id"),
)


list_menus = listing(
    _MENU_SELECT,
    _MENU_FIELDS,
    (
        ("service", "m.service", MENU_SERVICES),
        (
            "venue_code",
            "m.venue_id",
            records.id_filter(get_venue),
        ),
    ),
    mapper=_menu_dict,
)
