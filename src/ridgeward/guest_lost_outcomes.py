"""Lost property outcomes: claim, return, and disposal.

A valuable item needs a supervisor note before it leaves the
register by any outcome. Registering and listing found items
stay in guest_lost."""

from __future__ import annotations

from ridgeward import guest_common as gc
from ridgeward import terrain_common, timeutil, validation
from ridgeward import vocab_guest as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.guest_lost import _transition, get_lost_item
from ridgeward.store import Store


def _require_status(item: dict[str, object], allowed: tuple[str, ...], action: str) -> None:
    if item["status"] not in allowed:
        raise ConflictError(
            f"lost item {item['code']} is {item['status']} and cannot be {action}; "
            f"only {' or '.join(allowed)} items can",
            code="invalid_lost_item_state",
        )


def _supervisor_note(item: dict[str, object], note: str | None, action: str) -> str:
    """A valuable item leaves storage only under a supervisor note."""
    clean = validation.optional_text(note, "supervisor_note", max_length=300)
    if item["valuable"] and not clean:
        raise ValidationError(
            f"lost item {item['code']} is valuable; {action} requires --supervisor-note",
            code="supervisor_note_required",
        )
    return clean


def claim_item(
    store: Store,
    actor: str,
    code: str,
    *,
    claimant_name: str,
    proof: str,
    at: str | None = None,
) -> dict[str, object]:
    """Match a claimant's proof against the distinguishing detail."""
    clean_claimant = validation.require_text(claimant_name, "claimant_name", max_length=160)
    clean_proof = validation.require_text(proof, "proof", max_length=300)
    claimed = gc.past_datetime(at, "at")
    with store.write_transaction():
        item = get_lost_item(store.conn, code)
        _require_status(item, ("stored",), "claimed")
        gc.require_not_before(claimed, gc.stored_datetime(item["found_at"]), "at", "found_at")
        if gc.normalize_proof(clean_proof) != gc.normalize_proof(
            str(item["distinguishing_detail"])
        ):
            raise ConflictError(
                f"proof does not match the distinguishing detail of lost item {item['code']}",
                code="proof_mismatch",
            )
        _transition(
            store,
            actor,
            item,
            {
                "status": "claimed",
                "claimant_name": clean_claimant,
                "claim_proof": clean_proof,
                "claimed_at": timeutil.format_datetime(claimed),
            },
            {"code": item["code"], "claimant_name": clean_claimant},
            "claim",
        )
    return get_lost_item(store.conn, code)


def return_item(
    store: Store,
    actor: str,
    code: str,
    *,
    at: str | None = None,
    supervisor_note: str | None = None,
) -> dict[str, object]:
    """Hand a claimed item back; unclaimed items stay in storage."""
    returned = gc.past_datetime(at, "at")
    with store.write_transaction():
        item = get_lost_item(store.conn, code)
        _require_status(item, ("claimed",), "returned")
        gc.require_not_before(returned, gc.stored_datetime(item["claimed_at"]), "at", "claimed_at")
        note = _supervisor_note(item, supervisor_note, "return")
        _transition(
            store,
            actor,
            item,
            {
                "status": "returned",
                "returned_at": timeutil.format_datetime(returned),
                "supervisor_note": note or item["supervisor_note"],
            },
            {"code": item["code"], "claimant_name": item["claimant_name"]},
            "return",
        )
    return get_lost_item(store.conn, code)


def dispose_item(
    store: Store,
    actor: str,
    code: str,
    *,
    method: str,
    on: str | None = None,
    supervisor_note: str | None = None,
) -> dict[str, object]:
    """Dispose of an unclaimed item once retention has elapsed."""
    clean_method = validation.require_choice(method, "method", vocab.DISPOSAL_METHODS)
    disposed_on = terrain_common.past_date(on, "on")
    with store.write_transaction():
        item = get_lost_item(store.conn, code)
        if item["status"] == "claimed":
            raise ConflictError(
                f"lost item {item['code']} is claimed by {item['claimant_name']} "
                "and cannot be disposed of",
                code="item_claimed",
            )
        _require_status(item, ("stored",), "disposed of")
        retention_until = gc.stored_date(item["retention_until"])
        if disposed_on < retention_until:
            remaining = (retention_until - disposed_on).days
            raise ConflictError(
                f"lost item {item['code']} is retained until "
                f"{timeutil.format_date(retention_until)}; {remaining} day(s) remain",
                code="retention_not_elapsed",
            )
        note = _supervisor_note(item, supervisor_note, "disposal")
        _transition(
            store,
            actor,
            item,
            {
                "status": "disposed",
                "disposed_on": timeutil.format_date(disposed_on),
                "disposal_method": clean_method,
                "supervisor_note": note or item["supervisor_note"],
            },
            {"code": item["code"], "method": clean_method},
            "dispose",
        )
    return get_lost_item(store.conn, code)
