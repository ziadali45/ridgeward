"""Ticketing schema.

Migration 30 adds pass products with their blackout dates, entry
gates, passes sold to named holders, the sale behind each pass
(exact-cent list, discount, paid, commission, and refund amounts),
and gate scans with their accept/refuse verdict. Append-only like
every era: a schema change is a new entry, never an edit to a
released migration.
"""

from __future__ import annotations

TICKETING_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        30,
        """
        CREATE TABLE ticket_products (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL, kind TEXT NOT NULL,
        validity_days INTEGER NOT NULL, points INTEGER,
        price_cents INTEGER NOT NULL, age_band TEXT NOT NULL,
        min_age INTEGER NOT NULL, max_age INTEGER,
        zone_id INTEGER REFERENCES zones(id),
        refund_cutoff_on TEXT, status TEXT NOT NULL DEFAULT 'active',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_ticket_products_kind_status
            ON ticket_products(kind, status);
        CREATE TABLE ticket_blackouts (
        id INTEGER PRIMARY KEY,
        product_id INTEGER NOT NULL REFERENCES ticket_products(id),
        blackout_on TEXT NOT NULL, reason TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL, UNIQUE(product_id, blackout_on)
        );
        CREATE INDEX idx_ticket_blackouts_date
            ON ticket_blackouts(blackout_on, product_id);
        CREATE TABLE ticket_gates (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        zone_id INTEGER NOT NULL REFERENCES zones(id), name TEXT NOT NULL,
        points_cost INTEGER NOT NULL DEFAULT 1,
        duplicate_window_minutes INTEGER NOT NULL DEFAULT 5,
        status TEXT NOT NULL DEFAULT 'open',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_ticket_gates_zone_status
            ON ticket_gates(zone_id, status);
        CREATE TABLE ticket_passes (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        product_id INTEGER NOT NULL REFERENCES ticket_products(id),
        holder_name TEXT NOT NULL, birth_date TEXT NOT NULL,
        age_at_sale INTEGER NOT NULL, valid_from TEXT NOT NULL,
        valid_until TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
        points_initial INTEGER, points_balance INTEGER,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_ticket_passes_product_status
            ON ticket_passes(product_id, status);
        CREATE INDEX idx_ticket_passes_validity
            ON ticket_passes(status, valid_until);
        CREATE TABLE ticket_sales (
        id INTEGER PRIMARY KEY,
        pass_id INTEGER NOT NULL UNIQUE REFERENCES ticket_passes(id),
        product_id INTEGER NOT NULL REFERENCES ticket_products(id),
        channel TEXT NOT NULL, partner_name TEXT NOT NULL DEFAULT '',
        sold_on TEXT NOT NULL, list_price_cents INTEGER NOT NULL,
        discount_pct INTEGER NOT NULL DEFAULT 0,
        discount_cents INTEGER NOT NULL DEFAULT 0,
        paid_cents INTEGER NOT NULL,
        commission_pct INTEGER NOT NULL DEFAULT 0,
        commission_cents INTEGER NOT NULL DEFAULT 0,
        refund_cents INTEGER NOT NULL DEFAULT 0,
        commission_clawback_cents INTEGER NOT NULL DEFAULT 0,
        refunded_on TEXT, refund_reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_ticket_sales_sold_channel
            ON ticket_sales(sold_on, channel);
        CREATE INDEX idx_ticket_sales_product
            ON ticket_sales(product_id, sold_on);
        CREATE TABLE ticket_scans (
        id INTEGER PRIMARY KEY,
        pass_id INTEGER NOT NULL REFERENCES ticket_passes(id),
        gate_id INTEGER NOT NULL REFERENCES ticket_gates(id),
        scanned_at TEXT NOT NULL, result TEXT NOT NULL,
        reason TEXT NOT NULL, points_deducted INTEGER NOT NULL DEFAULT 0,
        duplicate INTEGER NOT NULL DEFAULT 0, minutes_since_last INTEGER,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_ticket_scans_pass_at
            ON ticket_scans(pass_id, scanned_at);
        CREATE INDEX idx_ticket_scans_gate_at
            ON ticket_scans(gate_id, scanned_at);
        """,
    ),
)
