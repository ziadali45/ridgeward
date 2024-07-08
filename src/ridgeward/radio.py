"""Radio channels and member radio checks.

The communications log lives in ``radio_log``. A retired channel
takes no new traffic; restricted channels refuse routine traffic
so emergency capacity stays clear.
"""

from __future__ import annotations

import re

from ridgeward import members, records, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_CHANNEL_FIELDS = ("id", "code", "name", "frequency", "purpose", "status", "notes")
_CHECK_FIELDS = ("id", "channel_code", "member_code", "checked_at", "result", "location")
# VHF/UHF style frequency in MHz with up to four decimals, e.g. 146.520.
FREQUENCY_PATTERN = re.compile(r"^\d{2,3}\.\d{1,4}$")


get_channel = records.code_getter(
    "SELECT * FROM radio_channels WHERE code = ?",
    _CHANNEL_FIELDS,
    "radio channel",
    "channel_not_found",
)


def create_channel(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    frequency: str,
    purpose: str = "patrol",
    status: str = "active",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "channel code")
    clean_name = validation.require_text(name, "name", max_length=120)
    clean_frequency = validation.require_text(frequency, "frequency", max_length=16)
    if not FREQUENCY_PATTERN.match(clean_frequency):
        raise ValidationError(
            f"frequency must look like 146.520 MHz, got {frequency!r}", code="invalid_frequency"
        )
    clean_purpose = validation.require_choice(purpose, "purpose", vocab.CHANNEL_PURPOSES)
    clean_status = validation.require_choice(status, "status", vocab.CHANNEL_STATUSES)
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        clash = store.conn.execute(
            "SELECT code FROM radio_channels WHERE frequency = ? AND status != 'retired'",
            (clean_frequency,),
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                f"frequency {clean_frequency} is already used by channel {clash['code']}",
                code="duplicate_frequency",
            )
        records.ensure_code_available(
            store.conn,
            "radio_channels",
            clean_code,
            label="radio channel",
            error_code="duplicate_channel_code",
        )
        store.insert_register(
            actor,
            "radio_channel",
            "INSERT INTO radio_channels(code, name, frequency, purpose, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_frequency,
                clean_purpose,
                clean_status,
                clean_notes,
            ),
            clean_code,
        )
    return get_channel(store.conn, clean_code)


set_channel_status = records.status_setter(
    get_channel, vocab.CHANNEL_STATUSES, "radio_channels", "radio_channel", "channel"
)


list_channels = listing(
    "SELECT * FROM radio_channels ",
    _CHANNEL_FIELDS,
    (("status", "status", vocab.CHANNEL_STATUSES), ("purpose", "purpose", vocab.CHANNEL_PURPOSES)),
    search_columns=(),
    order_by="code",
)


def _usable_channel(store: Store, code: str, *, routine: bool) -> dict[str, object]:
    channel = get_channel(store.conn, code)
    if channel["status"] == "retired":
        raise ConflictError(f"channel {channel['code']} is retired", code="channel_retired")
    if routine and channel["status"] == "restricted":
        raise ConflictError(
            f"channel {channel['code']} is restricted to emergency traffic",
            code="channel_restricted",
        )
    return channel


list_checks = listing(
    "SELECT c.*, ch.code AS channel_code, m.code AS member_code FROM radio_checks c "
    "JOIN radio_channels ch ON ch.id = c.channel_id "
    "JOIN members m ON m.id = c.member_id ",
    _CHECK_FIELDS,
    (
        (
            "member_code",
            "c.member_id",
            lambda conn, v: members.member_id(conn, str(v)) if v else None,
        ),
        ("result", "c.result", vocab.RADIO_CHECK_RESULTS),
    ),
    search_columns=(),
    order_by="c.checked_at DESC, c.id DESC",
)
