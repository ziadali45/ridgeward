"""Group visit changes: updates and status advance.

Split from guest_groups, which keeps creating and listing
group visits. Updates reprice the visit from its kind and
headcount exactly as creation does, and advancing earns each
status in order, so a group is never confirmed or completed
without the steps before it standing on record.
"""

from __future__ import annotations

from ridgeward import guest_common as gc
from ridgeward import records, timeutil, validation
from ridgeward import vocab_guest as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.guest_groups import _bounded, _clean_visit_on, _pricing, _transition, get_group
from ridgeward.store import Store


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
            changed,
            {"code": group["code"], "fields": sorted(changed)},
            "update",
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
        records.require_transition(vocab.GROUP_TRANSITIONS, group, clean_status, "guest group")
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
            {"status": clean_status},
            {"code": group["code"], "from": group["status"], "to": clean_status},
            "advance",
        )
    return get_group(store.conn, code)
