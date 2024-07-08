"""Radio communications log: traffic replayed against incidents.

Split from radio, which keeps channels and member checks.
Emergency and medical traffic must name the incident it belongs
to, so the log can be replayed against the incident timeline; a
retired channel takes no new traffic and restricted channels
refuse routine traffic so emergency capacity stays clear.
"""

from __future__ import annotations

from ridgeward import incidents, records, timeutil, validation, vocab
from ridgeward.errors import ValidationError
from ridgeward.radio import _usable_channel, get_channel
from ridgeward.store import Store

_LOG_SELECT = (
    "SELECT l.*, c.code AS channel_code, i.code AS incident_code FROM radio_log l "
    "JOIN radio_channels c ON c.id = l.channel_id "
    "LEFT JOIN incidents i ON i.id = l.incident_id "
)
_LOG_FIELDS: tuple[str, ...] = records.field_tuple(
    "id channel_code incident_code logged_at from_call to_call kind message"
)


def log_message(
    store: Store,
    actor: str,
    *,
    channel_code: str,
    from_call: str,
    to_call: str,
    message: str,
    kind: str = "routine",
    incident_code: str | None = None,
    logged_at: str | None = None,
) -> dict[str, object]:
    clean_from = validation.require_text(from_call, "from_call", max_length=60)
    clean_to = validation.require_text(to_call, "to_call", max_length=60)
    if clean_from.casefold() == clean_to.casefold():
        raise ValidationError("from_call and to_call must differ", code="radio_self_call")
    clean_message = validation.require_text(message, "message", max_length=1000)
    clean_kind = validation.require_choice(kind, "kind", vocab.RADIO_LOG_KINDS)
    if clean_kind in ("emergency", "medical") and not incident_code:
        raise ValidationError(
            f"{clean_kind} traffic must name its incident", code="incident_required"
        )
    logged = timeutil.parse_datetime(logged_at, "logged_at") if logged_at else timeutil.now_utc()
    if logged > timeutil.now_utc():
        raise ValidationError("logged_at must not be in the future", code="date_in_future")
    with store.write_transaction():
        channel = _usable_channel(store, channel_code, routine=clean_kind == "routine")
        incident_pk = None
        if incident_code:
            incident_pk = records.record_id(incidents.get_incident(store.conn, incident_code))
        new_id = store.insert_audited(
            actor,
            "radio_log",
            "radio_channel",
            "INSERT INTO radio_log(channel_id, incident_id, logged_at, from_call, to_call, "
            "kind, message, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                channel["id"],
                incident_pk,
                timeutil.format_datetime(logged),
                clean_from,
                clean_to,
                clean_kind,
                clean_message,
                timeutil.now_stamp(),
            ),
            lambda new_id: {"code": channel["code"], "kind": clean_kind, "log_id": new_id},
            entity_id=records.record_id(channel),
        )
    row = store.conn.execute(_LOG_SELECT + "WHERE l.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _LOG_FIELDS)


def list_log(
    conn: records.Connection,
    *,
    channel_code: str | None = None,
    incident_code: str | None = None,
    kind: str | None = None,
    limit: int = 200,
) -> list[dict[str, object]]:
    channel_pk = records.record_id(get_channel(conn, channel_code)) if channel_code else None
    incident_pk = (
        records.record_id(incidents.get_incident(conn, incident_code)) if incident_code else None
    )
    clean_kind = validation.optional_choice(kind, "kind", vocab.RADIO_LOG_KINDS)
    clean_limit = validation.require_int(limit, "limit", minimum=1, maximum=5000)
    return records.list_rows(
        conn,
        _LOG_SELECT + "WHERE (? IS NULL OR l.channel_id = ?) AND (? IS NULL OR l.incident_id = ?) "
        "AND (? IS NULL OR l.kind = ?) ORDER BY l.logged_at, l.id LIMIT ?",
        (
            channel_pk,
            channel_pk,
            incident_pk,
            incident_pk,
            clean_kind,
            clean_kind,
            clean_limit,
        ),
        _LOG_FIELDS,
    )
