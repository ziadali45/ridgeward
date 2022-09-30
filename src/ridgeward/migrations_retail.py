"""Retail shop schema.

Migration 36 adds shops in zones, their products (exact-cent price
and cost, tax in basis points, exact stock with a reorder point),
sales whose lines snapshot price, cost, and tax at the till with
discounts capped by whole percent, payments that earn completion
only when they cover the total, returns and exchanges inside a
whole-day window with exact-cent refunds, a stock movement log
that doubles as the shrinkage record, and suppliers with purchase
orders received in part at a recorded cost variance. Append-only
like every era: a schema change is a new entry, never an edit.
"""

from __future__ import annotations

RETAIL_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        36,
        """
        CREATE TABLE retail_shops (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, kind TEXT NOT NULL,
        zone_id INTEGER NOT NULL REFERENCES zones(id),
        status TEXT NOT NULL DEFAULT 'closed', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_retail_shops_zone_status ON retail_shops(zone_id, status);
        CREATE TABLE retail_products (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        shop_id INTEGER NOT NULL REFERENCES retail_shops(id),
        name TEXT NOT NULL, category TEXT NOT NULL,
        price_cents INTEGER NOT NULL, cost_cents INTEGER NOT NULL DEFAULT 0,
        tax_bps INTEGER NOT NULL DEFAULT 875,
        stock_units INTEGER NOT NULL DEFAULT 0,
        reorder_point INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'active', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_retail_products_shop ON retail_products(shop_id, status, category);
        CREATE TABLE retail_sales (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        shop_id INTEGER NOT NULL REFERENCES retail_shops(id),
        customer_name TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'open',
        discount_pct INTEGER NOT NULL DEFAULT 0,
        discount_reason TEXT NOT NULL DEFAULT '',
        opened_at TEXT NOT NULL, completed_at TEXT,
        void_reason TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_retail_sales_shop_status ON retail_sales(shop_id, status, opened_at);
        CREATE TABLE retail_sale_lines (
        id INTEGER PRIMARY KEY,
        sale_id INTEGER NOT NULL REFERENCES retail_sales(id),
        product_id INTEGER NOT NULL REFERENCES retail_products(id),
        product_code TEXT NOT NULL, product_name TEXT NOT NULL,
        category TEXT NOT NULL, quantity INTEGER NOT NULL,
        unit_price_cents INTEGER NOT NULL, unit_cost_cents INTEGER NOT NULL,
        tax_bps INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_retail_sale_lines_sale ON retail_sale_lines(sale_id, product_id);
        CREATE TABLE retail_sale_payments (
        id INTEGER PRIMARY KEY,
        sale_id INTEGER NOT NULL REFERENCES retail_sales(id),
        method TEXT NOT NULL, amount_cents INTEGER NOT NULL,
        reference TEXT NOT NULL DEFAULT '', paid_at TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_retail_sale_payments_sale ON retail_sale_payments(sale_id, paid_at);
        CREATE TABLE retail_returns (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        sale_id INTEGER NOT NULL REFERENCES retail_sales(id),
        product_id INTEGER NOT NULL REFERENCES retail_products(id),
        quantity INTEGER NOT NULL, condition TEXT NOT NULL,
        refund_cents INTEGER NOT NULL,
        exchange_product_id INTEGER REFERENCES retail_products(id),
        exchange_quantity INTEGER NOT NULL DEFAULT 0,
        exchange_cents INTEGER NOT NULL DEFAULT 0,
        net_cents INTEGER NOT NULL, method TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '', returned_at TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_retail_returns_sale ON retail_returns(sale_id, product_id);
        CREATE TABLE retail_stock_movements (
        id INTEGER PRIMARY KEY,
        product_id INTEGER NOT NULL REFERENCES retail_products(id),
        kind TEXT NOT NULL, delta_units INTEGER NOT NULL,
        stock_after INTEGER NOT NULL, cost_cents INTEGER NOT NULL DEFAULT 0,
        reason TEXT NOT NULL DEFAULT '', ref_code TEXT NOT NULL DEFAULT '',
        occurred_at TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_retail_movements_product
        ON retail_stock_movements(product_id, occurred_at);
        CREATE INDEX idx_retail_movements_kind ON retail_stock_movements(kind, occurred_at);
        CREATE TABLE retail_suppliers (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        contact TEXT NOT NULL DEFAULT '', lead_days INTEGER NOT NULL DEFAULT 7,
        status TEXT NOT NULL DEFAULT 'active', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE retail_purchase_orders (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        supplier_id INTEGER NOT NULL REFERENCES retail_suppliers(id),
        shop_id INTEGER NOT NULL REFERENCES retail_shops(id),
        status TEXT NOT NULL DEFAULT 'open', expected_on TEXT,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_retail_orders_shop ON retail_purchase_orders(shop_id, status, expected_on);
        CREATE TABLE retail_po_lines (
        id INTEGER PRIMARY KEY,
        order_id INTEGER NOT NULL REFERENCES retail_purchase_orders(id),
        product_id INTEGER NOT NULL REFERENCES retail_products(id),
        quantity_ordered INTEGER NOT NULL, quantity_received INTEGER NOT NULL DEFAULT 0,
        unit_cost_cents INTEGER NOT NULL,
        received_cost_cents INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_retail_po_lines_order ON retail_po_lines(order_id, product_id);
        """,
    ),
)
