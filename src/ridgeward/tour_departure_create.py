"""Tour departure creation with vehicle and overlap rules.

Split from ``tour_departures``: creating a departure and its
guards; fetching and listing departures stay there."""

from __future__ import annotations

from datetime import timedelta

from ridgeward import dining_common as dc
from ridgeward import (
    fleet,
    members,
    records,
    timeutil,
    validation,
)
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.tour_departures import get_departure
from ridgeward.tour_products import require_active_product
from ridgeward.vocab_tour import (
    DEPARTURE_OCCUPYING_STATUSES,
    VEHICLE_PRODUCT_KIND,
)


def _require_vehicle(
    conn: records.Connection, product_kind: str, vehicle_code: str | None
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
    conn: records.Connection,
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
        duration = dc.num(product, "duration_minutes")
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
        dc.create_coded(
            store,
            actor,
            table="tour_departures",
            entity="tour_departure",
            label="tour departure",
            duplicate_code="duplicate_departure_code",
            code=clean_code,
            columns=(
                "code product_id guide_member_id vehicle_id starts_at ends_at "
                "duration_minutes capacity status notes "
            ),
            literals={"status": "scheduled"},
            values=(
                clean_code,
                records.record_id(product),
                records.record_id(guide),
                vehicle_pk,
                start_text,
                end_text,
                duration,
                dc.num(product, "capacity"),
                dc.clean_notes(notes),
            ),
        )
    return get_departure(store.conn, clean_code)
