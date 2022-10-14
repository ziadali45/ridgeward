"""Tour departures: one product, one guide, one start time.

Scheduling snapshots the product's duration and capacity onto the
departure, links an active member as guide, and -- for snowcat
products only -- a snowcat vehicle in service. A guide or vehicle
cannot be in two places at once: overlapping departures that still
occupy their time are refused, while windows that merely touch
(one tour back as the next leaves) are fine.

Confirmation is earned, never asserted: the guide must hold the
certifications the product kind requires, valid on the departure
date, the manifest must carry at least one live booking, and every
live booking must have a signed waiver. A weather hold sends a
departure back through ``scheduled``, so confirmation is re-earned
after the weather clears. Cancelling a departure refunds every
live booking in full, to the cent, in the same transaction.
``full`` and seats left are derived from live guests against the
snapshotted capacity, never stored.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import fleet, members, records, timeutil, validation
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.tour_common import (
    audit_status,
    clean_notes,
    create_coded,
    list_params,
    manifest,
    num,
    ratio_round,
    require_qualified_guide,
    require_reason,
)
from ridgeward.tour_products import get_product, require_active_product
from ridgeward.vocab_tour import (
    DEPARTURE_OCCUPYING_STATUSES,
    DEPARTURE_STATUSES,
    DEPARTURE_TRANSITIONS,
    GUIDE_CERTIFICATIONS,
    PRODUCT_KINDS,
    VEHICLE_PRODUCT_KIND,
)

_DEPARTURE_SELECT = (
    "SELECT d.*, p.code AS product_code, p.name AS product_name, "
    "p.kind AS product_kind, p.price_cents AS product_price_cents, "
    "m.code AS guide_code, m.name AS guide_name, m.status AS guide_status, "
    "v.code AS vehicle_code, v.status AS vehicle_status, "
    "(SELECT COUNT(*) FROM tour_bookings b WHERE b.departure_id = d.id "
    "AND b.status IN ('booked', 'checked_in')) AS live_bookings, "
    "(SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
    "WHERE b.departure_id = d.id AND b.status IN ('booked', 'checked_in')) "
    "AS live_guests, "
    "(SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
    "WHERE b.departure_id = d.id AND b.status = 'checked_in') AS checked_in_guests, "
    "(SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
    "WHERE b.departure_id = d.id AND b.status = 'no_show') AS no_show_guests, "
    "(SELECT COUNT(*) FROM tour_bookings b WHERE b.departure_id = d.id "
    "AND b.status IN ('booked', 'checked_in') AND b.waiver_signed = 0) "
    "AS unsigned_bookings, "
    "(SELECT COALESCE(SUM(b.total_cents), 0) FROM tour_bookings b "
    "WHERE b.departure_id = d.id AND b.status IN ('booked', 'checked_in')) "
    "AS live_total_cents, "
    "(SELECT COUNT(*) FROM tour_incidents i WHERE i.departure_id = d.id) "
    "AS incidents_count, "
    "(SELECT COALESCE(SUM(e.beacon_issued + e.shovel_issued + e.probe_issued "
    "- e.beacon_returned - e.shovel_returned - e.probe_returned "
    "- e.beacon_lost - e.shovel_lost - e.probe_lost), 0) "
    "FROM tour_equipment_issues e JOIN tour_bookings b ON b.id = e.booking_id "
    "WHERE b.departure_id = d.id) AS equipment_outstanding "
    "FROM tour_departures d "
    "JOIN tour_products p ON p.id = d.product_id "
    "JOIN members m ON m.id = d.guide_member_id "
    "LEFT JOIN vehicles v ON v.id = d.vehicle_id "
)
_DEPARTURE_FIELDS_TEXT = (
    "id code product_code product_name product_kind guide_code guide_name "
    "guide_status vehicle_code vehicle_status starts_at ends_at "
    "duration_minutes capacity status status_reason refund_cents "
    "live_bookings live_guests checked_in_guests no_show_guests "
    "unsigned_bookings live_total_cents incidents_count "
    "equipment_outstanding notes"
)
_DEPARTURE_FIELDS: tuple[str, ...] = tuple(_DEPARTURE_FIELDS_TEXT.split())


def _departure_dict(row: sqlite3.Row) -> dict[str, object]:
    departure = records.row_dict(row, _DEPARTURE_FIELDS)
    capacity = num(departure, "capacity")
    live = num(departure, "live_guests")
    departure["seats_left"] = capacity - live
    departure["is_full"] = live >= capacity
    departure["occupancy_pct_x10"] = ratio_round(live * 1_000, capacity)
    departure["guide_id"] = int(row["guide_member_id"])
    return departure


_get_raw = mapped_getter(
    _DEPARTURE_SELECT + "WHERE d.code = ?",
    "tour departure",
    "departure_not_found",
    _departure_dict,
)


def _enrich_guides(conn: sqlite3.Connection, rows: list[dict[str, object]]) -> None:
    """Attach guide qualification to departure views in one query.

    Qualification depends on the product kind and the departure
    date, so it is evaluated from the certification register in
    bulk: every guide on the page, one query, no per-row lookup.
    """
    if not rows:
        return
    guide_ids = sorted({num(row, "guide_id") for row in rows})
    marks = ", ".join("?" for _ in guide_ids)
    certs: dict[int, list[tuple[str, str, str]]] = {guide_id: [] for guide_id in guide_ids}
    for cert in conn.execute(
        f"SELECT member_id, kind, issued_on, expires_on FROM certifications "
        f"WHERE member_id IN ({marks})",
        tuple(guide_ids),
    ).fetchall():
        certs[int(cert["member_id"])].append(
            (str(cert["kind"]), str(cert["issued_on"]), str(cert["expires_on"]))
        )
    for row in rows:
        day = str(row["starts_at"])[:10]
        held = {
            kind
            for kind, issued, expires in certs[num(row, "guide_id")]
            if issued <= day <= expires
        }
        required = GUIDE_CERTIFICATIONS[str(row["product_kind"])]
        missing = [kind for kind in required if kind not in held]
        row["guide_qualified"] = row["guide_status"] == "active" and not missing
        row["guide_missing_certs"] = missing


def get_departure(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    departure = _get_raw(conn, code)
    _enrich_guides(conn, [departure])
    return departure


def _require_vehicle(
    conn: sqlite3.Connection, product_kind: str, vehicle_code: str | None
) -> int | None:
    """Snowcat departures take an in-service snowcat; others none."""
    if product_kind != VEHICLE_PRODUCT_KIND:
        if vehicle_code:
            raise ConflictError(
                f"a {product_kind} departure takes no vehicle, got {vehicle_code}",
                code="vehicle_not_applicable",
            )
        return None
    if not vehicle_code:
        raise ConflictError("a snowcat departure requires a vehicle", code="vehicle_required")
    vehicle = fleet.get_vehicle(conn, vehicle_code)
    if vehicle["kind"] != "snowcat":
        raise ConflictError(
            f"vehicle {vehicle['code']} is a {vehicle['kind']}, not a snowcat",
            code="vehicle_not_snowcat",
        )
    if vehicle["status"] != "in_service":
        raise ConflictError(
            f"vehicle {vehicle['code']} is {vehicle['status']}, not in service",
            code="vehicle_not_in_service",
        )
    return records.record_id(vehicle)


def _require_no_overlap(
    conn: sqlite3.Connection,
    *,
    column: str,
    owner_pk: int,
    owner_label: str,
    starts_at: str,
    ends_at: str,
) -> None:
    """Refuse double-booking a guide or vehicle across departures."""
    occupying = ", ".join(f"'{status}'" for status in DEPARTURE_OCCUPYING_STATUSES)
    clash = conn.execute(
        f"SELECT code, starts_at, ends_at FROM tour_departures "
        f"WHERE {column} = ? AND status IN ({occupying}) "
        "AND starts_at < ? AND ends_at > ? ORDER BY starts_at LIMIT 1",
        (owner_pk, ends_at, starts_at),
    ).fetchone()
    if clash is not None:
        raise ConflictError(
            f"{owner_label} already on departure {clash['code']} "
            f"{clash['starts_at']} to {clash['ends_at']}",
            code="departure_overlap",
        )


def create_departure(
    store: Store,
    actor: str,
    *,
    code: str,
    product_code: str,
    guide_code: str,
    starts_at: str,
    vehicle_code: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "departure code")
    start = timeutil.parse_datetime(starts_at, "starts_at")
    with store.write_transaction():
        product = require_active_product(store.conn, product_code)
        guide = members.active_member(
            store.conn, guide_code, "tour guide", error_code="guide_not_active"
        )
        vehicle_pk = _require_vehicle(store.conn, str(product["kind"]), vehicle_code)
        duration = num(product, "duration_minutes")
        end = start + timedelta(minutes=duration)
        start_text = timeutil.format_datetime(start)
        end_text = timeutil.format_datetime(end)
        _require_no_overlap(
            store.conn,
            column="guide_member_id",
            owner_pk=records.record_id(guide),
            owner_label=f"guide {guide['code']}",
            starts_at=start_text,
            ends_at=end_text,
        )
        if vehicle_pk is not None:
            _require_no_overlap(
                store.conn,
                column="vehicle_id",
                owner_pk=vehicle_pk,
                owner_label=f"vehicle {vehicle_code}",
                starts_at=start_text,
                ends_at=end_text,
            )
        create_coded(
            store,
            actor,
            table="tour_departures",
            entity="tour_departure",
            label="tour departure",
            duplicate_code="duplicate_departure_code",
            code=clean_code,
            sql=(
                "INSERT INTO tour_departures(code, product_id, guide_member_id, "
                "vehicle_id, starts_at, ends_at, duration_minutes, capacity, status, "
                "notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(product),
                records.record_id(guide),
                vehicle_pk,
                start_text,
                end_text,
                duration,
                num(product, "capacity"),
                clean_notes(notes),
            ),
        )
    return get_departure(store.conn, clean_code)


def list_departures(
    conn: sqlite3.Connection,
    *,
    product_code: str | None = None,
    guide_code: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", DEPARTURE_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", PRODUCT_KINDS)
    product_pk = records.record_id(get_product(conn, product_code)) if product_code else None
    guide_pk = members.member_id(conn, guide_code) if guide_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _DEPARTURE_SELECT
        + "WHERE (? IS NULL OR d.product_id = ?) AND (? IS NULL OR d.guide_member_id = ?) "
        "AND (? IS NULL OR p.kind = ?) AND (? IS NULL OR d.status = ?) "
        "AND (? IS NULL OR date(d.starts_at) >= ?) "
        "AND (? IS NULL OR date(d.starts_at) <= ?) "
        "AND (? IS NULL OR d.code LIKE ? ESCAPE '\\' "
        "OR p.name LIKE ? ESCAPE '\\' OR m.name LIKE ? ESCAPE '\\') "
        "ORDER BY d.starts_at, d.code",
        list_params(
            (product_pk, guide_pk, clean_kind, clean_status),
            from_on,
            to_on,
            pattern,
            pattern_slots=3,
        ),
    ).fetchall()
    departures = [_departure_dict(row) for row in rows]
    _enrich_guides(conn, departures)
    return departures


def _confirm(store: Store, departure: dict[str, object]) -> None:
    """The earned-confirmation checks, inside the write transaction."""
    guide = members.get_member(store.conn, str(departure["guide_code"]))
    starts = timeutil.parse_stored_datetime(str(departure["starts_at"]))
    require_qualified_guide(store.conn, guide, str(departure["product_kind"]), starts)
    if departure["vehicle_code"] and departure["vehicle_status"] != "in_service":
        raise ConflictError(
            f"vehicle {departure['vehicle_code']} is {departure['vehicle_status']}, not in service",
            code="vehicle_not_in_service",
        )
    manifest_row = manifest(store.conn, records.record_id(departure))
    if manifest_row["live_bookings"] == 0:
        raise ConflictError(
            f"departure {departure['code']} has no live bookings to confirm",
            code="departure_no_bookings",
        )
    if manifest_row["unsigned_bookings"] > 0:
        raise ConflictError(
            f"departure {departure['code']} has {manifest_row['unsigned_bookings']} "
            "live booking(s) without a signed waiver",
            code="waiver_incomplete",
        )


def _cancel_with_refunds(
    store: Store, actor: str, departure: dict[str, object], reason: str
) -> int:
    """Refund every live booking in full; returns the refund total.

    Weather and operator cancellations are the house's decision,
    so no cancellation tier applies: each live booking is refunded
    its whole total with a zero fee, audited booking by booking,
    inside the caller's single write transaction.
    """
    live = store.conn.execute(
        "SELECT id, code, total_cents FROM tour_bookings "
        "WHERE departure_id = ? AND status IN ('booked', 'checked_in') ORDER BY code",
        (records.record_id(departure),),
    ).fetchall()
    stamp = timeutil.now_stamp()
    refund_total = 0
    for booking in live:
        refund = int(booking["total_cents"])
        refund_total += refund
        store.conn.execute(
            "UPDATE tour_bookings SET status = 'cancelled', refund_cents = ?, "
            "cancellation_fee_cents = 0, cancel_reason = ?, settled_at = ?, "
            "updated_at = ? WHERE id = ?",
            (refund, reason, stamp, stamp, booking["id"]),
        )
        store.audit(
            actor,
            "status",
            "tour_booking",
            int(booking["id"]),
            {
                "code": booking["code"],
                "from": "live",
                "to": "cancelled",
                "reason": reason,
                "refund_cents": refund,
                "departure": departure["code"],
            },
        )
    store.conn.execute(
        "UPDATE tour_departures SET refund_cents = ? WHERE id = ?",
        (refund_total, departure["id"]),
    )
    return refund_total


def set_departure_status(
    store: Store,
    actor: str,
    code: str,
    status: str,
    *,
    reason: str | None = None,
) -> dict[str, object]:
    """Confirm, hold, resume, depart, complete, or cancel a departure.

    Holds and cancellations always state why -- the weather or the
    operator decision is the record guests argue from later -- and
    departing requires a manifest that has actually checked in.
    """
    clean_status = validation.require_choice(status, "status", DEPARTURE_STATUSES)
    clean_reason = (
        require_reason(reason, f"move a departure to {clean_status}")
        if clean_status in ("weather_hold", "cancelled")
        else validation.optional_text(reason, "reason", max_length=300)
    )
    with store.write_transaction():
        departure = get_departure(store.conn, code)
        records.require_transition(
            DEPARTURE_TRANSITIONS,
            str(departure["status"]),
            clean_status,
            "tour departure",
            str(departure["code"]),
        )
        extra: dict[str, object] = {}
        if clean_status == "confirmed":
            _confirm(store, departure)
        elif clean_status == "departed":
            manifest_row = manifest(store.conn, records.record_id(departure))
            if manifest_row["checked_in_guests"] == 0 or manifest_row["booked_guests"] > 0:
                raise ConflictError(
                    f"departure {departure['code']} cannot depart with "
                    f"{manifest_row['booked_guests']} guest(s) not checked in "
                    f"and {manifest_row['checked_in_guests']} checked in",
                    code="manifest_not_checked_in",
                )
        elif clean_status == "cancelled":
            extra["refund_cents"] = _cancel_with_refunds(store, actor, departure, clean_reason)
        audit_status(
            store,
            actor,
            table="tour_departures",
            entity="tour_departure",
            record=departure,
            status=clean_status,
            reason=clean_reason,
            extra=extra,
        )
    return get_departure(store.conn, code)
