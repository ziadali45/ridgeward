"""Rescue dogs and their certifications.

A dog is registered to one active handler and starts in training.
Operational status is gated on a valid avalanche-search
certification, checked on the day of the status change, and
retirement is terminal. Certifications are assessed by an active
member other than the handler, and two certifications of the same
kind may not cover overlapping windows, so renewal is a new record
after the old one lapses or is superseded by dates that do not clash.
"""

from __future__ import annotations

from ridgeward import k9_common, members, records, timeutil, validation, vocab_k9
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store


def create_dog(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    breed: str,
    born_on: str,
    sex: str,
    handler_code: str,
    status: str = "training",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "dog code")
    clean_name = validation.require_text(name, "name", max_length=80)
    clean_breed = validation.require_text(breed, "breed", max_length=80)
    born = timeutil.parse_date(born_on, "born_on")
    if born > timeutil.today_utc():
        raise ValidationError("born_on must not be in the future", code="date_in_future")
    clean_sex = validation.require_choice(sex, "sex", vocab_k9.DOG_SEXES)
    clean_status = validation.require_choice(status, "status", vocab_k9.DOG_STATUSES)
    if clean_status == "operational":
        raise ConflictError(
            "a new dog has no certification yet; register it in training "
            "and move it to operational once certified",
            code="k9_certification_required",
        )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        handler = members.active_member(store.conn, handler_code, "handler")
        records.ensure_code_available(
            store.conn, "k9_dogs", clean_code, "dog", "duplicate_dog_code"
        )
        store.insert_audited(
            actor,
            "create",
            "k9_dog",
            "INSERT INTO k9_dogs(code, name, breed, born_on, sex, status, "
            "handler_id, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_breed,
                timeutil.format_date(born),
                clean_sex,
                clean_status,
                handler["id"],
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "handler": handler["code"], "status": clean_status},
        )
    return k9_common.get_dog(store.conn, clean_code)


def list_dogs(
    conn: records.Connection,
    *,
    status: str | None = None,
    handler_code: str | None = None,
    search: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_k9.DOG_STATUSES)
    handler_pk = members.member_id(conn, handler_code) if handler_code else None
    pattern = validation.search_pattern(search)
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    rows = conn.execute(
        k9_common.DOG_SELECT
        + "WHERE (? IS NULL OR d.status = ?) AND (? IS NULL OR d.handler_id = ?) "
        "AND (? IS NULL OR d.name LIKE ? ESCAPE '\\' OR d.code LIKE ? ESCAPE '\\' "
        "OR d.breed LIKE ? ESCAPE '\\') ORDER BY d.code",
        (clean_status, clean_status, handler_pk, handler_pk, *((pattern,) * 4)),
    ).fetchall()
    return [k9_common.dog_dict(row, when) for row in rows]


def change_dog_status(
    store: Store,
    actor: str,
    code: str,
    new_status: str,
    *,
    on_date: str | None = None,
) -> dict[str, object]:
    clean_status = validation.require_choice(new_status, "status", vocab_k9.DOG_STATUSES)
    when = timeutil.parse_date(on_date, "on_date") if on_date else timeutil.today_utc()
    with store.write_transaction():
        dog = k9_common.get_dog(store.conn, code, when)
        records.require_transition(vocab_k9.DOG_TRANSITIONS, dog, clean_status, "dog")
        if clean_status == "operational":
            k9_common.require_operational_cert(store.conn, dog, when)
        store.execute_audited(
            actor,
            "status",
            "k9_dog",
            records.record_id(dog),
            "UPDATE k9_dogs SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), dog["id"]),
            {
                "code": dog["code"],
                "from": dog["status"],
                "to": clean_status,
                "on_date": timeutil.format_date(when),
            },
        )
    return k9_common.get_dog(store.conn, code, when)


def update_dog(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    breed: str | None = None,
    handler_code: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    updates = validation.collect_updates(
        ("name", name, validation.text("name", 80)),
        ("breed", breed, validation.text("breed", 80)),
        ("notes", notes, validation.optional("notes")),
    )
    if not updates and handler_code is None:
        raise ValidationError("nothing to update: pass at least one field", code="no_changes")
    with store.write_transaction():
        dog = k9_common.get_dog(store.conn, code)
        k9_common.require_not_retired(dog, "updating the record")
        detail: dict[str, object] = {"code": dog["code"], "fields": sorted(updates)}
        if handler_code is not None:
            handler = members.active_member(store.conn, handler_code, "handler")
            if handler["code"] == dog["handler_code"]:
                raise ConflictError(
                    f"dog {dog['code']} is already handled by {handler['code']}",
                    code="handler_unchanged",
                )
            updates["handler_id"] = handler["id"]
            detail["handler_from"] = dog["handler_code"]
            detail["handler_to"] = handler["code"]
            detail["fields"] = sorted((set(updates) - {"handler_id"}) | {"handler"})
        assignments = ", ".join(f"{field} = ?" for field in updates)
        store.execute_audited(
            actor,
            "update",
            "k9_dog",
            records.record_id(dog),
            f"UPDATE k9_dogs SET {assignments}, updated_at = ? WHERE id = ?",
            (*updates.values(), timeutil.now_stamp(), dog["id"]),
            detail,
        )
    return k9_common.get_dog(store.conn, code)
