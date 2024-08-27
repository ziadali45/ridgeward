"""Accessibility request lifecycle: guide assignment and advance.

Split from guest_access, which keeps listing requests;
creation lives in ``guest_access_create``. Assigning a guide requires an active member free
for the whole window; advancing earns confirmed only with a
guide standing assigned, and completed only from confirmed,
never reached directly from requested.
"""

from __future__ import annotations

from ridgeward import guest_common as gc
from ridgeward import members, records, timeutil, validation
from ridgeward import vocab_guest as vocab
from ridgeward.errors import ConflictError
from ridgeward.guest_access import _transition, get_request
from ridgeward.guest_access_create import _require_no_overlap
from ridgeward.store import Store


def assign_guide(store: Store, actor: str, code: str, *, guide_code: str) -> dict[str, object]:
    """Assign or replace the guide; the guide must be free that window."""
    with store.write_transaction():
        request = get_request(store.conn, code)
        if request["status"] not in vocab.ACCESS_LIVE_STATUSES:
            raise ConflictError(
                f"accessibility request {request['code']} is {request['status']} "
                "and takes no guide",
                code="invalid_access_state",
            )
        guide = members.active_member(store.conn, guide_code, "guide")
        guide_id = records.record_id(guide)
        _require_no_overlap(
            store.conn,
            column="guide_member_id",
            owner_id=guide_id,
            starts=gc.stored_datetime(request["starts_at"]),
            ends=gc.stored_datetime(request["ends_at"]),
            exclude_id=records.record_id(request),
            label=f"guide {guide['code']}",
            error_code="guide_overlap",
        )
        _transition(
            store,
            actor,
            request,
            {
                "guide_member_id": guide_id,
                "status": "assigned" if request["status"] == "requested" else request["status"],
            },
            {"code": request["code"], "guide_code": guide["code"]},
            "assign",
        )
    return get_request(store.conn, code)


def advance_request(
    store: Store,
    actor: str,
    code: str,
    *,
    status: str,
    at: str | None = None,
) -> dict[str, object]:
    """Confirm, complete, cancel, or no-show a request, in earned order."""
    clean_status = validation.require_choice(status, "status", vocab.ACCESS_ADVANCE_STATUSES)
    moment = timeutil.parse_datetime(at, "at") if at else None
    with store.write_transaction():
        request = get_request(store.conn, code)
        records.require_transition(
            vocab.ACCESS_TRANSITIONS, request, clean_status, "accessibility request"
        )
        if clean_status == "confirmed":
            if request["kind"] in vocab.GUIDE_REQUIRED_KINDS and request["guide_code"] is None:
                raise ConflictError(
                    f"accessibility request {request['code']} is a {request['kind']} "
                    "and confirms only with a guide assigned",
                    code="guide_required",
                )
            if (
                request["kind"] in vocab.EQUIPMENT_REQUIRED_KINDS
                and request["equipment_code"] is None
            ):
                raise ConflictError(
                    f"accessibility request {request['code']} is a {request['kind']} "
                    "and confirms only with inventory linked",
                    code="equipment_required",
                )
        if clean_status in ("completed", "no_show") and moment is not None:
            gc.require_not_before(
                moment, gc.stored_datetime(request["starts_at"]), "at", "starts_at"
            )
        _transition(
            store,
            actor,
            request,
            {"status": clean_status},
            {"code": request["code"], "from": request["status"], "to": clean_status},
            "advance",
        )
    return get_request(store.conn, code)
