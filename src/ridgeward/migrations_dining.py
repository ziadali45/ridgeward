"""On-mountain dining schema.

Migration 33 adds dining venues in zones, their menus and menu
items (exact-cent prices, allergen and dietary sets stored as
comma-joined vocabularies, 86'd availability), reservations whose
overlapping parties share the venue's seats, tabs with priced lines,
comp/tip/void adjustments and payments (tax in basis points, change
recorded on overpayment), ingredients with par levels and a stock
movement log that doubles as the waste and spoilage record, and
member-linked venue roster shifts. Append-only like every era: a
schema change is a new entry, never an edit to a released migration.
"""

from __future__ import annotations

DINING_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        33,
        """
        CREATE TABLE dining_venues (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL, kind TEXT NOT NULL,
        zone_id INTEGER NOT NULL REFERENCES zones(id),
        seats INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'closed',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dining_venues_zone_status
            ON dining_venues(zone_id, status);
        CREATE TABLE dining_menus (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        venue_id INTEGER NOT NULL REFERENCES dining_venues(id),
        name TEXT NOT NULL, service TEXT NOT NULL,
        starts_minute INTEGER NOT NULL, ends_minute INTEGER NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dining_menus_venue
            ON dining_menus(venue_id, service);
        CREATE TABLE dining_items (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        menu_id INTEGER NOT NULL REFERENCES dining_menus(id),
        name TEXT NOT NULL, category TEXT NOT NULL,
        price_cents INTEGER NOT NULL,
        allergens TEXT NOT NULL DEFAULT '',
        dietary TEXT NOT NULL DEFAULT '',
        available INTEGER NOT NULL DEFAULT 1,
        prep_minutes INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dining_items_menu_available
            ON dining_items(menu_id, available);
        CREATE TABLE dining_reservations (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        venue_id INTEGER NOT NULL REFERENCES dining_venues(id),
        guest_name TEXT NOT NULL, party_size INTEGER NOT NULL,
        starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        duration_minutes INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'booked',
        contact TEXT NOT NULL DEFAULT '',
        status_reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dining_reservations_venue_window
            ON dining_reservations(venue_id, status, starts_at, ends_at);
        CREATE TABLE dining_tabs (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        venue_id INTEGER NOT NULL REFERENCES dining_venues(id),
        reservation_id INTEGER REFERENCES dining_reservations(id),
        guest_name TEXT NOT NULL, table_label TEXT NOT NULL DEFAULT '',
        covers INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'open',
        tax_bps INTEGER NOT NULL DEFAULT 875,
        tip_cents INTEGER NOT NULL DEFAULT 0,
        opened_at TEXT NOT NULL, closed_at TEXT,
        void_reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dining_tabs_venue_status
            ON dining_tabs(venue_id, status, opened_at);
        CREATE TABLE dining_tab_lines (
        id INTEGER PRIMARY KEY,
        tab_id INTEGER NOT NULL REFERENCES dining_tabs(id),
        item_id INTEGER NOT NULL REFERENCES dining_items(id),
        item_code TEXT NOT NULL, item_name TEXT NOT NULL,
        quantity INTEGER NOT NULL, unit_price_cents INTEGER NOT NULL,
        line_total_cents INTEGER NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dining_tab_lines_tab
            ON dining_tab_lines(tab_id, item_id);
        CREATE TABLE dining_tab_adjustments (
        id INTEGER PRIMARY KEY,
        tab_id INTEGER NOT NULL REFERENCES dining_tabs(id),
        kind TEXT NOT NULL, amount_cents INTEGER NOT NULL DEFAULT 0,
        reason TEXT NOT NULL DEFAULT '', at TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dining_tab_adjustments_tab
            ON dining_tab_adjustments(tab_id, kind);
        CREATE TABLE dining_tab_payments (
        id INTEGER PRIMARY KEY,
        tab_id INTEGER NOT NULL REFERENCES dining_tabs(id),
        method TEXT NOT NULL, amount_cents INTEGER NOT NULL,
        reference TEXT NOT NULL DEFAULT '', paid_at TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dining_tab_payments_tab
            ON dining_tab_payments(tab_id, paid_at);
        CREATE TABLE dining_ingredients (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        venue_id INTEGER NOT NULL REFERENCES dining_venues(id),
        name TEXT NOT NULL, unit TEXT NOT NULL,
        stock_units INTEGER NOT NULL DEFAULT 0,
        par_units INTEGER NOT NULL DEFAULT 0,
        cost_cents_per_unit INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dining_ingredients_venue
            ON dining_ingredients(venue_id, code);
        CREATE TABLE dining_stock_movements (
        id INTEGER PRIMARY KEY,
        ingredient_id INTEGER NOT NULL REFERENCES dining_ingredients(id),
        kind TEXT NOT NULL, delta_units INTEGER NOT NULL,
        stock_after INTEGER NOT NULL, cost_cents INTEGER NOT NULL DEFAULT 0,
        reason TEXT NOT NULL DEFAULT '', occurred_at TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dining_stock_movements_ingredient
            ON dining_stock_movements(ingredient_id, occurred_at);
        CREATE INDEX idx_dining_stock_movements_kind
            ON dining_stock_movements(kind, occurred_at);
        CREATE TABLE dining_roster_shifts (
        id INTEGER PRIMARY KEY,
        venue_id INTEGER NOT NULL REFERENCES dining_venues(id),
        member_id INTEGER NOT NULL REFERENCES members(id),
        role TEXT NOT NULL, starts_at TEXT NOT NULL,
        ends_at TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dining_roster_venue_window
            ON dining_roster_shifts(venue_id, starts_at, ends_at);
        CREATE INDEX idx_dining_roster_member_window
            ON dining_roster_shifts(member_id, starts_at, ends_at);
        """,
    ),
)
