"""Field-operations schema era, continued: migrations 14-15.

Split from ``migrations_field`` (12-13) at the version seam; the
SQL is verbatim and append-only. ``migrations`` assembles the
eras in version order and the store checks contiguity before
applying anything.
"""

from __future__ import annotations

FIELD_LATE_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        14,
        """
        CREATE TABLE radio_channels (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            frequency TEXT NOT NULL,
            purpose TEXT NOT NULL DEFAULT 'patrol',
            status TEXT NOT NULL DEFAULT 'active',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE radio_log (
            id INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL REFERENCES radio_channels(id),
            incident_id INTEGER REFERENCES incidents(id),
            logged_at TEXT NOT NULL,
            from_call TEXT NOT NULL,
            to_call TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'routine',
            message TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_radio_log_channel_time ON radio_log(channel_id, logged_at);
        CREATE INDEX idx_radio_log_incident ON radio_log(incident_id, logged_at);
        CREATE TABLE radio_checks (
            id INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL REFERENCES radio_channels(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            checked_at TEXT NOT NULL,
            result TEXT NOT NULL,
            location TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_radio_checks_member ON radio_checks(member_id, checked_at);
        CREATE TABLE rate_cards (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            service TEXT NOT NULL,
            unit TEXT NOT NULL,
            rate_cents INTEGER NOT NULL,
            effective_from TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_rate_cards_service ON rate_cards(service, effective_from);
        CREATE TABLE invoices (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            incident_id INTEGER REFERENCES incidents(id),
            payer_name TEXT NOT NULL,
            payer_email TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'draft',
            issued_on TEXT,
            due_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_invoices_status_due ON invoices(status, due_on);
        CREATE TABLE invoice_lines (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            service TEXT NOT NULL,
            description TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_rate_cents INTEGER NOT NULL,
            amount_cents INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_invoice_lines_invoice ON invoice_lines(invoice_id);
        CREATE TABLE invoice_payments (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            paid_at TEXT NOT NULL,
            amount_cents INTEGER NOT NULL,
            method TEXT NOT NULL,
            reference TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_payments_invoice ON invoice_payments(invoice_id, paid_at);
        """,
    ),
    (
        15,
        """
        CREATE TABLE volunteers (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            email TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'applicant',
            joined_on TEXT,
            orientation_on TEXT,
            waiver_on TEXT,
            emergency_contact TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE volunteer_hours (
            id INTEGER PRIMARY KEY,
            volunteer_id INTEGER NOT NULL REFERENCES volunteers(id),
            zone_id INTEGER REFERENCES zones(id),
            worked_on TEXT NOT NULL,
            minutes INTEGER NOT NULL,
            activity TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_volunteer_hours ON volunteer_hours(volunteer_id, worked_on);
        CREATE TABLE safety_campaigns (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            theme TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'planned',
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            audience TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE signs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER NOT NULL REFERENCES zones(id),
            campaign_id INTEGER REFERENCES safety_campaigns(id),
            kind TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'in_place',
            condition TEXT NOT NULL DEFAULT 'good',
            installed_on TEXT,
            last_inspected_on TEXT,
            next_due_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_signs_zone_status ON signs(zone_id, status);
        CREATE INDEX idx_signs_due ON signs(status, next_due_on);
        CREATE TABLE sign_inspections (
            id INTEGER PRIMARY KEY,
            sign_id INTEGER NOT NULL REFERENCES signs(id),
            inspector_member_id INTEGER REFERENCES members(id),
            inspected_on TEXT NOT NULL,
            condition TEXT NOT NULL,
            action TEXT NOT NULL DEFAULT 'none',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_inspections_sign ON sign_inspections(sign_id, inspected_on);
        """,
    ),
)
