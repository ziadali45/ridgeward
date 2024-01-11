"""Typed field extraction and the register-importer specification DSL.

Import payloads arrive as untyped JSON/CSV rows. Every importer reads
its fields through these helpers so a wrong type, a missing required
integer, or a malformed weekday list fails loudly with a stable code
instead of being coerced, clamped, or skipped.
"""

from __future__ import annotations

from collections.abc import Callable

from ridgeward import validation
from ridgeward.errors import ValidationError
from ridgeward.store import Store


def _text_field(record: dict[str, object], field: str, default: str = "") -> str:
    value = record.get(field, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text, got {value!r}", code="invalid_type")
    return value


def _optional_text_field(record: dict[str, object], field: str) -> str | None:
    value = record.get(field)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text, got {value!r}", code="invalid_type")
    return value


def _optional_int_field(record: dict[str, object], field: str) -> int | None:
    value = record.get(field)
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be an integer, got {value!r}", code="invalid_type")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            raise ValidationError(
                f"{field} must be an integer, got {value!r}", code="invalid_int"
            ) from None
    raise ValidationError(f"{field} must be an integer, got {value!r}", code="invalid_type")


def _required_int_field(record: dict[str, object], field: str) -> int:
    value = _optional_int_field(record, field)
    if value is None:
        raise ValidationError(f"{field} is required", code="missing_field")
    return value


def _weekdays_field(record: dict[str, object]) -> str | None:
    """Weekdays as the export comma list, or a JSON list of day codes."""
    value = record.get("weekdays")
    if value is None or value == "":
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(day, str) for day in value):
        return ",".join(value) or None
    raise ValidationError(
        f"weekdays must be text or a list of day codes, got {value!r}", code="invalid_type"
    )


def _bool_field(record: dict[str, object], field: str, default: bool = False) -> bool:
    value = record.get(field, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0", ""):
        return value.strip().lower() in ("true", "1")
    raise ValidationError(f"{field} must be a boolean, got {value!r}", code="invalid_type")


def _set_field(record: dict[str, object], field: str) -> tuple[str, ...]:
    """A vocabulary set as the export comma list, or a JSON list."""
    value = record.get(field)
    if value is None or value == "":
        return ()
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(",") if part.strip())
    if isinstance(value, list) and all(isinstance(part, str) for part in value):
        return tuple(value)
    raise ValidationError(
        f"{field} must be text or a list of codes, got {value!r}", code="invalid_type"
    )


_Record = dict[str, object]
_Importer = Callable[[Store, str, _Record], _Record]
# A status gate: statuses that may import, the default when absent,
# and the refusal for earned statuses import must not fabricate.
_Gate = tuple[tuple[str, ...], str, str, Callable[[str], str]]


def _build_kwargs(spec: str, record: _Record) -> dict[str, object]:
    """Extract create-function arguments from a field specification.

    One token per field: ``name`` text, ``name?`` optional text,
    ``name!`` required integer, ``name~`` optional integer,
    ``name~12`` integer defaulting to 12,
    ``name=active`` text defaulting to ``active``, ``name*`` a
    comma-list set, ``name#true`` a boolean defaulting to true. The
    specification
    is the import contract for the kind, read against the export
    field tuple beside it in ``exports``.
    """
    kwargs: dict[str, object] = {}
    for token in spec.split():
        if token.endswith("?"):
            kwargs[token[:-1]] = _optional_text_field(record, token[:-1])
        elif token.endswith("!"):
            kwargs[token[:-1]] = _required_int_field(record, token[:-1])
        elif "~" in token:
            field, _, default = token.partition("~")
            value = _optional_int_field(record, field)
            if value is None and default:
                value = int(default)
            kwargs[field] = value
        elif token.endswith("*"):
            kwargs[token[:-1]] = _set_field(record, token[:-1])
        elif "#" in token:
            field, _, default = token.partition("#")
            kwargs[field] = _bool_field(record, field, default == "true")
        elif "=" in token:
            field, _, default = token.partition("=")
            kwargs[field] = _text_field(record, field, default) or default
        else:
            kwargs[token] = _text_field(record, token)
    return kwargs


def _register_importer(
    fields: tuple[str, ...],
    label: str,
    create: Callable[..., _Record],
    spec: str,
    gate: _Gate | None = None,
    refuse: Callable[[_Record], None] | None = None,
) -> _Importer:
    """One register importer from its declaration.

    Every register import is the same shape: refuse unknown fields,
    refuse earned statuses where a gate stands, extract typed fields
    per the specification, and hand them to the area's create
    function, which re-validates and audits.
    """

    def importer(store: Store, actor: str, record: _Record) -> _Record:
        validation.reject_unknown_fields(record, fields, label)
        if gate is not None:
            allowed, default, code, message = gate
            status = _text_field(record, "status", default) or default
            if status not in allowed:
                raise ValidationError(message(status), code=code)
        if refuse is not None:
            refuse(record)
        return create(store, actor, **_build_kwargs(spec, record))

    return importer


def _earned_gate(label: str, allowed: tuple[str, ...], code: str, allowed_text: str) -> _Gate:
    """Refuse every status outside ``allowed`` as fabrication.

    The first allowed status is the default when a hand-written
    record omits status altogether, matching the create function
    landing the register in exactly that state.
    """
    return (
        allowed,
        allowed[0],
        code,
        lambda status: (
            f"{label} status {status!r} cannot be imported; only "
            f"{allowed_text} import, and status changes go through "
            "their own commands"
        ),
    )


def _zero_gate(field: str, label: str, code: str, earned_text: str) -> Callable[[_Record], None]:
    """Refuse a non-zero live count import must not fabricate.

    Some registers carry a count that is earned by work -- shelf
    stock by movements and receipts, for one -- so the export shows
    it and the import refuses it: the row lands empty and earns
    the count through its own commands.
    """

    def refuse(record: _Record) -> None:
        value = _optional_int_field(record, field)
        if value:
            raise ValidationError(
                f"{label} {field} {value} cannot be imported; only zero imports, and {earned_text}",
                code=code,
            )

    return refuse


def gated_importer(
    fields: tuple[str, ...],
    label: str,
    create: Callable[..., _Record],
    spec: str,
    gate_label: str,
    allowed: tuple[str, ...],
    code: str,
    allowed_text: str,
) -> _Importer:
    """A register importer behind its earned-status gate, stated once."""
    return _register_importer(
        fields, label, create, spec, gate=_earned_gate(gate_label, allowed, code, allowed_text)
    )
