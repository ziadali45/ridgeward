"""Fleet work order lines: parts and labour.

fleet_work opens and closes the order; this module records
the lines its total is built from. Parts settle quantity
times exact unit cents and labour exact minutes at an exact
hourly rate, rounded half up to the cent."""

from __future__ import annotations

from ridgeward import fleet_common as fc
from ridgeward import timeutil, validation, vocab_fleet
from ridgeward.errors import ValidationError
from ridgeward.fleet_work import _work_view
from ridgeward.fleet_work_close import _open_order
from ridgeward.store import Store


def _line_entry(store: Store, code: str, line_id: int, total: int) -> dict[str, object]:
    entry = _work_view(store.conn, code)
    entry["line_id"] = line_id
    entry["line_total_cents"] = total
    return entry


def add_part(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str,
    quantity: int,
    unit_cents: int,
) -> dict[str, object]:
    """One parts line: quantity times exact unit cents, no rounding."""
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_quantity = validation.require_int(
        quantity, "quantity", minimum=1, maximum=vocab_fleet.MAX_PART_QUANTITY
    )
    clean_unit = validation.require_int(
        unit_cents, "unit_cents", minimum=0, maximum=vocab_fleet.MAX_UNIT_CENTS
    )
    total = clean_quantity * clean_unit
    with store.write_transaction():
        order = _open_order(store, code, "new part lines")
        line_id = store.insert_audited(
            actor,
            "work_part",
            "fleet_work_order",
            "INSERT INTO fleet_work_parts(work_id, name, quantity, unit_cents, "
            "total_cents, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (order["id"], clean_name, clean_quantity, clean_unit, total, timeutil.now_stamp()),
            lambda line_id: {
                "code": code,
                "line_id": line_id,
                "name": clean_name,
                "total_cents": total,
            },
            entity_id=fc.num(order, "id"),
        )
    return _line_entry(store, code, line_id, total)


def add_labour(
    store: Store,
    actor: str,
    code: str,
    *,
    minutes: int,
    rate_cents_per_hour: int,
    member_code: str | None = None,
    mechanic: str = "",
    worked_on: str | None = None,
) -> dict[str, object]:
    """One labour line: exact minutes at an exact hourly rate.

    The line total is minutes times rate over sixty, rounded half
    up to the cent; the order total stays the sum of its lines.
    The mechanic is a member, a named outside mechanic, or both
    recorded side by side -- but never neither.
    """
    clean_minutes = validation.require_int(
        minutes, "minutes", minimum=1, maximum=vocab_fleet.MAX_LABOUR_MINUTES
    )
    clean_rate = validation.require_int(
        rate_cents_per_hour,
        "rate_cents_per_hour",
        minimum=0,
        maximum=vocab_fleet.MAX_RATE_CENTS_PER_HOUR,
    )
    clean_mechanic = validation.optional_text(mechanic, "mechanic", max_length=120)
    if not member_code and not clean_mechanic:
        raise ValidationError(
            "labour needs --member, --mechanic, or both", code="mechanic_required"
        )
    day = fc.clean_day(worked_on, "worked_on")
    total = fc.ratio_round(clean_minutes * clean_rate, 60)
    with store.write_transaction():
        order = _open_order(store, code, "new labour lines")
        if day < timeutil.parse_stored_date(str(order["opened_on"])):
            raise ValidationError(
                f"worked_on {timeutil.format_date(day)} precedes opened_on {order['opened_on']}",
                code="labour_before_open",
            )
        member_pk = None
        if member_code:
            from ridgeward import members

            member_pk = members.active_member_id(store.conn, member_code, "mechanic")
        line_id = store.insert_audited(
            actor,
            "work_labour",
            "fleet_work_order",
            "INSERT INTO fleet_work_labour(work_id, member_id, mechanic, minutes, "
            "rate_cents_per_hour, total_cents, worked_on, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                order["id"],
                member_pk,
                clean_mechanic,
                clean_minutes,
                clean_rate,
                total,
                timeutil.format_date(day),
                timeutil.now_stamp(),
            ),
            lambda line_id: {
                "code": code,
                "line_id": line_id,
                "minutes": clean_minutes,
                "total_cents": total,
            },
            entity_id=fc.num(order, "id"),
        )
    return _line_entry(store, code, line_id, total)
