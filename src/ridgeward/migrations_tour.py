"""Guided tour and snowcat tour schema.

Migration 36 adds tour products (kind, exact duration minutes,
capacity, exact-cent per-guest price, minimum age, ability level),
departures snapshotting capacity and duration from their product
with a member-linked guide and an optional fleet vehicle, bookings
snapshotting the per-guest price with party size, ability
attestation, youngest age, waiver state, and the exact-cent gross,
discount, total, fee, and refund that settle them, one avalanche
equipment issue per booking tracking beacon/shovel/probe counts
issued, returned, and lost with its exact-cent loss fee, and a
departure incident and turnaround log. Append-only like every era:
a schema change is a new entry, never an edit to a released
migration.
"""

from __future__ import annotations

TOUR_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        36,
        """
        CREATE TABLE tour_products (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, kind TEXT NOT NULL,
        duration_minutes INTEGER NOT NULL, capacity INTEGER NOT NULL,
        price_cents INTEGER NOT NULL, min_age INTEGER NOT NULL DEFAULT 0,
        ability_level TEXT NOT NULL DEFAULT 'first_time',
        status TEXT NOT NULL DEFAULT 'active', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_tour_products_kind_status ON tour_products(kind, status);
        CREATE TABLE tour_departures (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        product_id INTEGER NOT NULL REFERENCES tour_products(id),
        guide_member_id INTEGER NOT NULL REFERENCES members(id),
        vehicle_id INTEGER REFERENCES vehicles(id),
        starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        duration_minutes INTEGER NOT NULL, capacity INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'scheduled',
        status_reason TEXT NOT NULL DEFAULT '',
        refund_cents INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_tour_departures_product_window ON tour_departures(product_id, status,
        starts_at);
        CREATE INDEX idx_tour_departures_guide_window ON tour_departures(guide_member_id, starts_at,
        ends_at);
        CREATE INDEX idx_tour_departures_vehicle_window ON tour_departures(vehicle_id, starts_at,
        ends_at);
        CREATE TABLE tour_bookings (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        departure_id INTEGER NOT NULL REFERENCES tour_departures(id),
        guest_name TEXT NOT NULL, party_size INTEGER NOT NULL,
        ability_level TEXT NOT NULL, youngest_age INTEGER NOT NULL,
        waiver_signed INTEGER NOT NULL DEFAULT 0, waiver_signed_at TEXT,
        status TEXT NOT NULL DEFAULT 'booked',
        unit_price_cents INTEGER NOT NULL, gross_cents INTEGER NOT NULL,
        discount_cents INTEGER NOT NULL DEFAULT 0, total_cents INTEGER NOT NULL,
        cancellation_fee_cents INTEGER NOT NULL DEFAULT 0,
        refund_cents INTEGER NOT NULL DEFAULT 0,
        contact TEXT NOT NULL DEFAULT '', cancel_reason TEXT NOT NULL DEFAULT '',
        checked_in_at TEXT, settled_at TEXT,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_tour_bookings_departure_status ON tour_bookings(departure_id, status);
        CREATE INDEX idx_tour_bookings_guest ON tour_bookings(guest_name, status);
        CREATE TABLE tour_equipment_issues (
        id INTEGER PRIMARY KEY,
        booking_id INTEGER NOT NULL UNIQUE REFERENCES tour_bookings(id),
        beacon_issued INTEGER NOT NULL DEFAULT 0,
        shovel_issued INTEGER NOT NULL DEFAULT 0,
        probe_issued INTEGER NOT NULL DEFAULT 0,
        beacon_returned INTEGER NOT NULL DEFAULT 0,
        shovel_returned INTEGER NOT NULL DEFAULT 0,
        probe_returned INTEGER NOT NULL DEFAULT 0,
        beacon_lost INTEGER NOT NULL DEFAULT 0,
        shovel_lost INTEGER NOT NULL DEFAULT 0,
        probe_lost INTEGER NOT NULL DEFAULT 0,
        loss_fee_cents INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'issued',
        issued_at TEXT NOT NULL, returned_at TEXT,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_tour_issues_status ON tour_equipment_issues(status, issued_at);
        CREATE TABLE tour_incidents (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        departure_id INTEGER NOT NULL REFERENCES tour_departures(id),
        kind TEXT NOT NULL, severity TEXT NOT NULL,
        occurred_at TEXT NOT NULL, description TEXT NOT NULL,
        guests_affected INTEGER NOT NULL DEFAULT 0,
        turnaround_minutes INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_tour_incidents_departure ON tour_incidents(departure_id, occurred_at);
        CREATE INDEX idx_tour_incidents_kind ON tour_incidents(kind, severity, occurred_at);
        """,
    ),
)
