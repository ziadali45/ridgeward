"""Asset-lifecycle schema: register, procurement, recalls, warranty.

Migration 21 adds the equipment lifecycle tables: capital assets with
exact-cent depreciation inputs, purchase orders and their lines, recall
notices with per-asset quarantine tracking, and warranty claims.
Append-only like every era: a schema change is a new entry, never an
edit to a released migration.
"""

from __future__ import annotations

ASSET_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        21,
        """
        CREATE TABLE assets (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            equipment_id INTEGER REFERENCES equipment(id),
            purchase_order_line_id INTEGER REFERENCES purchase_order_lines(id),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            manufacturer TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            serial_number TEXT NOT NULL UNIQUE,
            acquired_on TEXT NOT NULL,
            purchase_cost_cents INTEGER NOT NULL,
            salvage_cents INTEGER NOT NULL DEFAULT 0,
            useful_life_months INTEGER NOT NULL,
            depreciation_method TEXT NOT NULL DEFAULT 'straight_line',
            warranty_months INTEGER NOT NULL DEFAULT 12,
            status TEXT NOT NULL DEFAULT 'in_service',
            zone_id INTEGER REFERENCES zones(id),
            retired_on TEXT,
            retirement_reason TEXT NOT NULL DEFAULT '',
            disposed_on TEXT,
            disposal_proceeds_cents INTEGER,
            gain_loss_cents INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_assets_status_kind ON assets(status, kind);
        CREATE INDEX idx_assets_manufacturer ON assets(manufacturer, model);
        CREATE TABLE purchase_orders (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            vendor TEXT NOT NULL,
            ordered_on TEXT NOT NULL,
            expected_on TEXT,
            status TEXT NOT NULL DEFAULT 'draft',
            sent_on TEXT,
            cancelled_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_purchase_orders_status ON purchase_orders(status, ordered_on);
        CREATE TABLE purchase_order_lines (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES purchase_orders(id),
            description TEXT NOT NULL,
            kind TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_cost_cents INTEGER NOT NULL,
            received_quantity INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_po_lines_order ON purchase_order_lines(order_id, id);
        CREATE TABLE recall_notices (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            manufacturer TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            serial_prefix TEXT NOT NULL DEFAULT '',
            serial_from TEXT NOT NULL DEFAULT '',
            serial_to TEXT NOT NULL DEFAULT '',
            severity TEXT NOT NULL,
            issued_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            description TEXT NOT NULL DEFAULT '',
            cleared_on TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_recalls_status ON recall_notices(status, severity);
        CREATE TABLE recall_assets (
            id INTEGER PRIMARY KEY,
            recall_id INTEGER NOT NULL REFERENCES recall_notices(id),
            asset_id INTEGER NOT NULL REFERENCES assets(id),
            quarantined_on TEXT NOT NULL,
            cleared_on TEXT,
            inspection_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (recall_id, asset_id)
        );
        CREATE INDEX idx_recall_assets_asset ON recall_assets(asset_id, cleared_on);
        CREATE TABLE warranty_claims (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            asset_id INTEGER NOT NULL REFERENCES assets(id),
            claimed_on TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'filed',
            cost_covered_cents INTEGER NOT NULL DEFAULT 0,
            resolution_note TEXT NOT NULL DEFAULT '',
            resolved_on TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_warranty_asset ON warranty_claims(asset_id, status);
        """,
    ),
)
