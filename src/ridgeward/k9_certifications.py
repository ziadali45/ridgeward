"""Rescue dog certifications: assessment, listing, and expiry.

A certification is assessed by an active member other than the
handler, and two certifications of the same kind may not cover
overlapping windows. The dog register itself lives in k9_dogs."""

from __future__ import annotations

from datetime import date, timedelta

from ridgeward import k9_common, members, records, timeutil, validation, vocab_k9
from ridgeward.errors import ConflictError, DuplicateError, ValidationError
from ridgeward.store import Store

_CERT_SELECT = (
    "SELECT c.*, d.code AS dog_code, d.status AS dog_status, "
    "a.code AS assessor_code FROM k9_certifications c "
    "JOIN k9_dogs d ON d.id = c.dog_id JOIN members a ON a.id = c.assessor_id "
)

_CERT_FIELDS_TEXT = "id dog_code dog_status kind issued_on expires_on assessor_code notes"

_CERT_FIELDS: tuple[str, ...] = tuple(_CERT_FIELDS_TEXT.split())


def _cert_dict(row: records.Row, as_of: date) -> dict[str, object]:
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
        assessor = members.active_member(store.conn, assessor_code, "assessor")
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
    conn: records.Connection,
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
    conn: records.Connection,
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
