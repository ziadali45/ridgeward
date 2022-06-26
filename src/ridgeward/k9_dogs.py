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

import sqlite3
from datetime import date, timedelta

from ridgeward import k9_common, members, records, timeutil, validation, vocab_k9
from ridgeward.errors import ConflictError, DuplicateError, ValidationError
from ridgeward.store import Store

_CERT_SELECT = (
    "SELECT c.*, d.code AS dog_code, d.status AS dog_status, "
    "a.code AS assessor_code FROM k9_certifications c "
    "JOIN k9_dogs d ON d.id = c.dog_id JOIN members a ON a.id = c.assessor_id "
)
_CERT_FIELDS = (
    "id",
    "dog_code",
    "dog_status",
    "kind",
    "issued_on",
    "expires_on",
    "assessor_code",
    "notes",
)


def _cert_dict(row: sqlite3.Row, as_of: date) -> dict[str, object]:
    cert = records.row_dict(row, _CERT_FIELDS)
    issued = timeutil.parse_stored_date(str(cert["issued_on"]))
    expires = timeutil.parse_stored_date(str(cert["expires_on"]))
    if as_of < issued:
        cert["state"] = "upcoming"
    elif as_of > expires:
        cert["state"] = "expired"
    else:
        cert["state"] = "valid"
    cert["days_to_expiry"] = (expires - as_of).days
    return cert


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
        handler = k9_common.active_member(store.conn, handler_code, "handler")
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
    conn: sqlite3.Connection,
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
        (
            clean_status,
            clean_status,
            handler_pk,
            handler_pk,
            pattern,
            pattern,
            pattern,
            pattern,
        ),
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
        records.require_transition(
            vocab_k9.DOG_TRANSITIONS,
            str(dog["status"]),
            clean_status,
            "dog",
            str(dog["code"]),
        )
        if clean_status == "operational":
            k9_common.require_operational_cert(store.conn, dog, when)
        store.conn.execute(
            "UPDATE k9_dogs SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), dog["id"]),
        )
        store.audit(
            actor,
            "status",
            "k9_dog",
            records.record_id(dog),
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
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = validation.require_text(name, "name", max_length=80)
    if breed is not None:
        updates["breed"] = validation.require_text(breed, "breed", max_length=80)
    if notes is not None:
        updates["notes"] = validation.optional_text(notes, "notes")
    if not updates and handler_code is None:
        raise ValidationError("nothing to update: pass at least one field", code="no_changes")
    with store.write_transaction():
        dog = k9_common.get_dog(store.conn, code)
        k9_common.require_not_retired(dog, "updating the record")
        detail: dict[str, object] = {"code": dog["code"], "fields": sorted(updates)}
        if handler_code is not None:
            handler = k9_common.active_member(store.conn, handler_code, "handler")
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
        store.conn.execute(
            f"UPDATE k9_dogs SET {assignments}, updated_at = ? WHERE id = ?",
            (*updates.values(), timeutil.now_stamp(), dog["id"]),
        )
        store.audit(actor, "update", "k9_dog", records.record_id(dog), detail)
    return k9_common.get_dog(store.conn, code)


def add_certification(
    store: Store,
    actor: str,
    *,
    dog_code: str,
    kind: str,
    issued_on: str,
    expires_on: str,
    assessor_code: str,
    notes: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab_k9.CERT_KINDS)
    issued = timeutil.parse_date(issued_on, "issued_on")
    expires = timeutil.parse_date(expires_on, "expires_on")
    if issued > timeutil.today_utc():
        raise ValidationError("issued_on must not be in the future", code="date_in_future")
    if expires <= issued:
        raise ValidationError(
            "expires_on must be after issued_on", code="certification_window_invalid"
        )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        dog = k9_common.get_dog(store.conn, dog_code)
        k9_common.require_not_retired(dog, "certification")
        born = timeutil.parse_stored_date(str(dog["born_on"]))
        if issued < born:
            raise ValidationError(
                "issued_on must not precede the dog's birth", code="date_before_birth"
            )
        assessor = k9_common.active_member(store.conn, assessor_code, "assessor")
        if assessor["code"] == dog["handler_code"]:
            raise ConflictError(
                f"assessor {assessor['code']} handles dog {dog['code']}; "
                "certification must be assessed independently",
                code="assessor_is_handler",
            )
        overlap = store.conn.execute(
            "SELECT id FROM k9_certifications WHERE dog_id = ? AND kind = ? "
            "AND issued_on <= ? AND expires_on >= ?",
            (
                dog["id"],
                clean_kind,
                timeutil.format_date(expires),
                timeutil.format_date(issued),
            ),
        ).fetchone()
        if overlap is not None:
            raise DuplicateError(
                f"dog {dog['code']} already holds a {clean_kind} certification "
                "covering that window",
                code="duplicate_k9_certification",
            )
        new_id = store.insert_audited(
            actor,
            "create",
            "k9_certification",
            "INSERT INTO k9_certifications(dog_id, kind, issued_on, expires_on, "
            "assessor_id, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                dog["id"],
                clean_kind,
                timeutil.format_date(issued),
                timeutil.format_date(expires),
                assessor["id"],
                clean_notes,
                stamp,
                stamp,
            ),
            {"dog": dog["code"], "kind": clean_kind, "assessor": assessor["code"]},
        )
    row = store.conn.execute(_CERT_SELECT + "WHERE c.id = ?", (new_id,)).fetchone()
    return _cert_dict(row, timeutil.today_utc())


def list_certifications(
    conn: sqlite3.Connection,
    *,
    dog_code: str | None = None,
    kind: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    clean_kind = validation.optional_choice(kind, "kind", vocab_k9.CERT_KINDS)
    dog_pk = records.record_id(k9_common.get_dog(conn, dog_code)) if dog_code else None
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    rows = conn.execute(
        _CERT_SELECT + "WHERE (? IS NULL OR c.dog_id = ?) AND (? IS NULL OR c.kind = ?) "
        "ORDER BY d.code, c.kind, c.expires_on",
        (dog_pk, dog_pk, clean_kind, clean_kind),
    ).fetchall()
    return [_cert_dict(row, when) for row in rows]


def expiring_certifications(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    within_days: int = vocab_k9.CERT_EXPIRY_WARNING_DAYS,
) -> list[dict[str, object]]:
    """Latest cert per dog+kind that is expired or expiring soon.

    A renewed certification supersedes the lapsed one, so only the
    record with the furthest expiry per dog and kind is judged, and
    retired dogs no longer need renewals.
    """
    window = validation.require_int(within_days, "within_days", minimum=0, maximum=365)
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    horizon = when + timedelta(days=window)
    rows = conn.execute(
        _CERT_SELECT + "WHERE d.status != 'retired' AND c.expires_on <= ? "
        "AND NOT EXISTS (SELECT 1 FROM k9_certifications newer "
        "WHERE newer.dog_id = c.dog_id AND newer.kind = c.kind "
        "AND newer.expires_on > c.expires_on) "
        "ORDER BY c.expires_on, d.code, c.kind",
        (timeutil.format_date(horizon),),
    ).fetchall()
    return [_cert_dict(row, when) for row in rows]
