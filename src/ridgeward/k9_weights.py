"""K9 weight logs in exact tenths of a kilogram.

Split from k9_health: veterinary visits and overdue care stay
there; weight logging lives here and is re-exported by k9_health.
A weight entry is refused before the dog's birth or in the future,
the same day guard vet visits use."""

from __future__ import annotations

from ridgeward import k9_common, records, timeutil, validation, vocab_k9
from ridgeward.store import Store

_WEIGHT_SELECT = (
    "SELECT w.*, d.code AS dog_code FROM k9_weight_logs w JOIN k9_dogs d ON d.id = w.dog_id "
)
_WEIGHT_FIELDS = ("id", "dog_code", "on_date", "kg_x10", "notes")


def add_weight(
    store: Store,
    actor: str,
    *,
    dog_code: str,
    on_date: str,
    kg_x10: int,
    notes: str = "",
) -> dict[str, object]:
    weight = validation.require_int(
        kg_x10,
        "kg_x10",
        minimum=vocab_k9.MIN_WEIGHT_KG_X10,
        maximum=vocab_k9.MAX_WEIGHT_KG_X10,
    )
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        dog, when = k9_common.checked_dog_day(store.conn, dog_code, on_date)
        previous = store.conn.execute(
            "SELECT kg_x10 FROM k9_weight_logs WHERE dog_id = ? AND on_date <= ? "
            "ORDER BY on_date DESC, id DESC LIMIT 1",
            (dog["id"], timeutil.format_date(when)),
        ).fetchone()
        new_id = store.insert_stamped(
            actor,
            "create",
            "k9_weight",
            "INSERT INTO k9_weight_logs(dog_id, on_date, kg_x10, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                dog["id"],
                timeutil.format_date(when),
                weight,
                clean_notes,
            ),
            {"dog": dog["code"], "kg_x10": weight},
        )
    row = store.conn.execute(_WEIGHT_SELECT + "WHERE w.id = ?", (new_id,)).fetchone()
    record = records.row_dict(row, _WEIGHT_FIELDS)
    record["change_kg_x10"] = weight - int(previous["kg_x10"]) if previous else None
    return record


def list_weights(conn: records.Connection, dog_code: str) -> list[dict[str, object]]:
    """Weight history for one dog, oldest first, with exact changes."""
    dog_pk = records.record_id(k9_common.get_dog(conn, dog_code))
    rows = conn.execute(
        _WEIGHT_SELECT + "WHERE w.dog_id = ? ORDER BY w.on_date, w.id", (dog_pk,)
    ).fetchall()
    history = []
    previous: int | None = None
    for row in rows:
        record = records.row_dict(row, _WEIGHT_FIELDS)
        weight = int(str(record["kg_x10"]))
        record["change_kg_x10"] = weight - previous if previous is not None else None
        previous = weight
        history.append(record)
    return history
