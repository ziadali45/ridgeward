"""Fleet work order closure: earned, both sides accounted.

Split from fleet_work: opening and reading orders stay there;
closure rules live here with the open-order guard lines use.
"""

from __future__ import annotations

from ridgeward import fleet_common as fc
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.fleet_work import _work_view
from ridgeward.store import Store

timeutil = fc.timeutil
validation = fc.validation


def _open_order(store: Store, code: str, action: str) -> dict[str, object]:
    entry = _work_view(store.conn, code)
    if entry["status"] != "open":
        raise ConflictError(
            f"work order {code} is {entry['status']}; no {action}",
            code="work_order_not_open",
        )
    return entry

def close_work_order(
    store: Store,
    actor: str,
    code: str,
    *,
    resolution: str,
    none_parts: bool = False,
    none_labour: bool = False,
    closed_on: str | None = None,
) -> dict[str, object]:
    """Close only when both sides of the account are explained.

    Each side is accounted for by recorded lines or by the
    explicit none declaration for that side; declaring none over
    recorded lines is a contradiction and refused, so the stored
    flags always agree with the lines they describe.
    """
    clean_resolution = validation.require_text(resolution, "resolution", max_length=300)
    day = fc.clean_day(closed_on, "closed_on")
    with store.write_transaction():
        order = _open_order(store, code, "closure")
        if day < timeutil.parse_stored_date(str(order["opened_on"])):
            raise ValidationError(
                f"closed_on {timeutil.format_date(day)} precedes opened_on {order['opened_on']}",
                code="close_before_open",
            )
        for side, lines, declared in (
            ("parts", fc.num(order, "part_lines"), none_parts),
            ("labour", fc.num(order, "labour_lines"), none_labour),
        ):
            if lines and declared:
                raise ConflictError(
                    f"work order {code} has {side} lines; --none-{side} contradicts them",
                    code=f"none_{side}_contradiction",
                )
            if not lines and not declared:
                raise ConflictError(
                    f"work order {code} has no {side} lines; record them or declare --none-{side}",
                    code=f"{side}_unaccounted",
                )
        store.execute_audited(
            actor,
            "work_close",
            "fleet_work_order",
            fc.num(order, "id"),
            "UPDATE fleet_work_orders SET status = 'closed', closed_on = ?, "
            "resolution = ?, none_parts = ?, none_labour = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_date(day),
                clean_resolution,
                int(none_parts),
                int(none_labour),
                timeutil.now_stamp(),
                order["id"],
            ),
            {
                "code": code,
                "total_cents": order["total_cents"],
                "none_parts": none_parts,
                "none_labour": none_labour,
            },
        )
    return _work_view(store.conn, code)
