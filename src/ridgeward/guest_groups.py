"""Group visits: school, corporate, community, and club parties.

A group books a visit date with an exact headcount and chaperone
count. The chaperone ratio is guests per chaperone by kind
(school 10, corporate 25, community 15, club 20) and the
requirement rounds up: 21 school guests need three chaperones.
A group may book short of the ratio while numbers settle, but
``confirmed`` is earned only once the ratio stands met. Lunch and
equipment bundles price per guest in exact cents -- chaperones are
never charged -- with a whole-percent group discount (5 percent
from 25 guests, 10 from 50) rounded half up to the cent.
"""

from __future__ import annotations

import sqlite3
from functools import partial

from ridgeward import guest_common as gc
from ridgeward import records, snowmaking_common, ticketing_common, timeutil, validation
from ridgeward import vocab_guest as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SELECT = "SELECT g.* FROM guest_groups g "
_FIELDS_TEXT = (
    "id code kind name contact_name visit_on duration_hours headcount chaperone_count "
    "required_chaperones lunch_per_person_cents equipment_per_person_cents "
    "subtotal_cents discount_pct discount_cents total_cents status notes"
)
_FIELDS: tuple[str, ...] = tuple(_FIELDS_TEXT.split())

_transition = partial(gc.transition, table="guest_groups", entity="guest_group")


def _group_dict(row: sqlite3.Row) -> dict[str, object]:
    group = records.row_dict(row, _FIELDS)
    group["chaperone_ratio"] = vocab.CHAPERONE_RATIOS[str(group["kind"])]
    group["chaperone_shortfall"] = max(
        0, gc.num(group, "required_chaperones") - gc.num(group, "chaperone_count")
    )
    group["per_person_cents"] = gc.num(group, "lunch_per_person_cents") + gc.num(
        group, "equipment_per_person_cents"
    )
    return group


def get_group(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SELECT + "WHERE g.code = ?", code, "guest group", "group_not_found"
    )
    return _group_dict(row)


def _pricing(
    kind: str, headcount: int, lunch_cents: int, equipment_cents: int
) -> dict[str, object]:
    """Required chaperones and exact-cent bundle totals for a group."""
    subtotal = headcount * (lunch_cents + equipment_cents)
    discount_pct = next(
        (pct for minimum, pct in vocab.GROUP_DISCOUNT_TIERS if headcount >= minimum), 0
    )
    discount = ticketing_common.pct_of_cents(subtotal, discount_pct)
    return {
        "required_chaperones": gc.ceil_div(headcount, vocab.CHAPERONE_RATIOS[kind]),
        "subtotal_cents": subtotal,
        "discount_pct": discount_pct,
        "discount_cents": discount,
        "total_cents": subtotal - discount,
    }


def _bounded(value: int, field: str, maximum: int, minimum: int = 0) -> int:
    """One exact whole count or bundle price inside its bounds."""
    return validation.require_int(value, field, minimum=minimum, maximum=maximum)


def _clean_visit_on(value: str) -> str:
    return timeutil.format_date(timeutil.parse_date(value, "visit_on"))


def create_group(
    store: Store,
    actor: str,
    code: str,
    *,
    kind: str,
    name: str,
    contact_name: str,
    visit_on: str,
    headcount: int,
    chaperone_count: int = 0,
    lunch_per_person_cents: int = 0,
    equipment_per_person_cents: int = 0,
    duration_hours: int = 4,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "group code")
    clean_kind = validation.require_choice(kind, "kind", vocab.GROUP_KINDS)
    visit = timeutil.parse_date(visit_on, "visit_on")
    guests = _bounded(headcount, "headcount", vocab.MAX_HEADCOUNT, 1)
    chaperones = _bounded(chaperone_count, "chaperone_count", vocab.MAX_CHAPERONES)
    lunch = _bounded(lunch_per_person_cents, "lunch_per_person_cents", vocab.MAX_BUNDLE_CENTS)
    equipment = _bounded(
        equipment_per_person_cents, "equipment_per_person_cents", vocab.MAX_BUNDLE_CENTS
    )
    hours = validation.require_int(
        duration_hours,
        "duration_hours",
        minimum=vocab.MIN_GROUP_HOURS,
        maximum=vocab.MAX_GROUP_HOURS,
    )
    pricing = _pricing(clean_kind, guests, lunch, equipment)
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "guest_groups", clean_code, "guest group", "duplicate_group_code"
        )
        store.insert_register(
            actor,
            "guest_group",
            "INSERT INTO guest_groups(code, kind, name, contact_name, visit_on, "
            "duration_hours, headcount, chaperone_count, required_chaperones, "
            "lunch_per_person_cents, equipment_per_person_cents, subtotal_cents, "
            "discount_pct, discount_cents, total_cents, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "?, ?, ?, 'booked', ?, ?, ?)",
            (
                clean_code,
                clean_kind,
                validation.require_text(name, "name", max_length=200),
                validation.require_text(contact_name, "contact_name", max_length=160),
                timeutil.format_date(visit),
                hours,
                guests,
                chaperones,
                pricing["required_chaperones"],
                lunch,
                equipment,
                pricing["subtotal_cents"],
                pricing["discount_pct"],
                pricing["discount_cents"],
                pricing["total_cents"],
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_group(store.conn, clean_code)


def list_groups(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    start, end = snowmaking_common.date_range(from_on, to_on)
    rows = records.filtered_rows(
        conn,
        _SELECT,
        _FIELDS,
        (
            ("g.status", validation.optional_choice(status, "status", vocab.GROUP_STATUSES)),
            ("g.kind", validation.optional_choice(kind, "kind", vocab.GROUP_KINDS)),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("g.code", "g.name", "g.contact_name"),
        order_by="g.visit_on",
        mapper=_group_dict,
    )
    if start is not None:
        rows = [r for r in rows if str(r["visit_on"]) >= timeutil.format_date(start)]
    if end is not None:
        rows = [r for r in rows if str(r["visit_on"]) <= timeutil.format_date(end)]
    return rows


def update_group(
    store: Store,
    actor: str,
    code: str,
    *,
    headcount: int | None = None,
    chaperone_count: int | None = None,
    lunch_per_person_cents: int | None = None,
    equipment_per_person_cents: int | None = None,
    visit_on: str | None = None,
    contact_name: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Settle a booked group's numbers; confirmed groups are locked."""
    with store.write_transaction():
        group = get_group(store.conn, code)
        if group["status"] != "booked":
            raise ConflictError(
                f"guest group {group['code']} is {group['status']} and no longer updates; "
                "only booked groups do",
                code="group_locked",
            )
        guests = (
            _bounded(headcount, "headcount", vocab.MAX_HEADCOUNT, 1)
            if headcount is not None
            else gc.num(group, "headcount")
        )
        lunch = (
            _bounded(lunch_per_person_cents, "lunch_per_person_cents", vocab.MAX_BUNDLE_CENTS)
            if lunch_per_person_cents is not None
            else gc.num(group, "lunch_per_person_cents")
        )
        equipment = (
            _bounded(
                equipment_per_person_cents, "equipment_per_person_cents", vocab.MAX_BUNDLE_CENTS
            )
            if equipment_per_person_cents is not None
            else gc.num(group, "equipment_per_person_cents")
        )
        updates: dict[str, object] = {
            "headcount": guests,
            "lunch_per_person_cents": lunch,
            "equipment_per_person_cents": equipment,
            **_pricing(str(group["kind"]), guests, lunch, equipment),
        }
        updates.update(
            validation.collect_updates(
                (
                    "chaperone_count",
                    chaperone_count,
                    validation.bounded("chaperone_count", vocab.MAX_CHAPERONES),
                ),
                ("visit_on", visit_on, _clean_visit_on),
                ("contact_name", contact_name, validation.text("contact_name")),
                ("notes", notes, validation.optional("notes")),
            )
        )
        changed = {key: value for key, value in updates.items() if group[key] != value}
        if not changed:
            raise ValidationError("nothing to update", code="no_changes")
        _transition(
            store,
            actor,
            group,
            "update",
            changed,
            {"code": group["code"], "fields": sorted(changed)},
        )
    return get_group(store.conn, code)


def advance_group(
    store: Store,
    actor: str,
    code: str,
    status: str,
    *,
    on: str | None = None,
) -> dict[str, object]:
    """Confirm (ratio met), complete (visit reached), or cancel."""
    clean_status = validation.require_choice(status, "status", vocab.GROUP_ADVANCE_STATUSES)
    with store.write_transaction():
        group = get_group(store.conn, code)
        records.require_transition(
            vocab.GROUP_TRANSITIONS,
            str(group["status"]),
            clean_status,
            "guest group",
            str(group["code"]),
        )
        if clean_status == "confirmed" and gc.num(group, "chaperone_shortfall") > 0:
            raise ConflictError(
                f"guest group {group['code']} needs {group['required_chaperones']} "
                f"chaperone(s) for {group['headcount']} guests at "
                f"{group['chaperone_ratio']} per chaperone, has {group['chaperone_count']}",
                code="chaperone_ratio_not_met",
            )
        if clean_status == "completed" and on is not None:
            completed_on = timeutil.parse_date(on, "on")
            if completed_on < gc.stored_date(group["visit_on"]):
                raise ValidationError(
                    f"guest group {group['code']} visits on {group['visit_on']} and "
                    f"cannot complete on {timeutil.format_date(completed_on)}",
                    code="completion_before_visit",
                )
        _transition(
            store,
            actor,
            group,
            "advance",
            {"status": clean_status},
            {"code": group["code"], "from": group["status"], "to": clean_status},
        )
    return get_group(store.conn, code)
