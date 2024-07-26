"""Shared handler plumbing: actor requirement and data-driven handlers.

Most CLI handlers are thin wrappers: resolve the actor for a mutation,
forward named arguments to one domain call, and map the payload to an
exit code. Writing that shape out per command repeated the same lines
hundreds of times, so a handler is now declared as data instead: the
domain callable, which argument attributes it receives positionally,
which it receives by keyword (with renames and small transforms where
the CLI spelling differs), and when the answer is negative. Handlers
with real logic of their own stay explicit functions.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import TypedDict, Unpack

from ridgeward import validation
from ridgeward.config import Settings
from ridgeward.errors import ValidationError
from ridgeward.store import Store

Result = tuple[object, int]
Handler = Callable[[Store, Settings, argparse.Namespace], Result]
# A keyword binding: argument attributes of the same name (one name,
# or several space-separated in one string), a (parameter, attribute)
# rename, or a rename plus a transform applied to the raw attribute
# value before the domain call sees it.
Field = str | tuple[str, str] | tuple[str, str, Callable[[object], object]]
Negative = Callable[[object, argparse.Namespace], bool]


def actor(settings: Settings) -> str:
    """Mutations are audited, so a handler must resolve an actor first."""
    if settings.actor is None:
        raise ValidationError(
            "mutations require an actor: pass --actor or set RIDGEWARD_ACTOR", code="actor_required"
        )
    return validation.require_actor(settings.actor)


def text_or_blank(value: object) -> str:
    """An optional CLI text flag as the domain's empty-string default."""
    return value if isinstance(value, str) else ""


# Field bindings shared by many commands, declared once.
NOTES: Field = ("notes", "notes", text_or_blank)
ZONE: Field = ("zone_code", "zone")


def blank(field: str) -> Field:
    """An optional text flag landing as the domain's empty string."""
    return (field, field, text_or_blank)


def split_csv(value: object) -> tuple[str, ...]:
    """A comma-separated CLI flag as a tuple of trimmed parts."""
    if not isinstance(value, str) or not value.strip():
        return ()
    return tuple(part.strip() for part in value.split(","))


def rows_negative(payload: object, _args: argparse.Namespace) -> bool:
    """A list answer is negative when it found something to report."""
    return isinstance(payload, list) and bool(payload)


def rows_where(field: str, *values: object) -> Negative:
    """A list answer is negative when a row's field matches.

    With values stated, a row matches when its field holds one of
    them; with none, when the field is truthy -- the overdue and
    open-status list rules every area stated by hand.
    """

    def check(payload: object, _args: argparse.Namespace) -> bool:
        return isinstance(payload, list) and any(
            isinstance(row, dict)
            and (row.get(field) in values if values else bool(row.get(field)))
            for row in payload
        )

    return check


def _record_negative(check: Callable[[dict[str, object]], bool]) -> Negative:
    """A record answer is negative when ``check`` holds for it."""

    def negative(payload: object, _args: argparse.Namespace) -> bool:
        return isinstance(payload, dict) and check(payload)

    return negative


def key_negative(key: str) -> Negative:
    """A record answer is negative when one of its counts is non-zero."""
    return _record_negative(lambda payload: bool(payload.get(key)))


def attention_read(call: Callable[..., object], *fields: Field) -> Handler:
    """A problem report: exits 1 when its attention count is non-zero."""
    return read(call, fields=fields, negative=key_negative("attention"))


def keys_negative(*keys: str) -> Negative:
    """A record answer is negative when any of its counts is non-zero."""
    return _record_negative(lambda payload: any(payload.get(key) for key in keys))


def value_negative(key: str, value: object) -> Negative:
    """A record answer is negative when one field holds a named value."""
    return _record_negative(lambda payload: payload.get(key) == value)


def flag_rows_negative(flag: str) -> Negative:
    """Rows are negative only when the caller asked to surface them."""

    def check(payload: object, args: argparse.Namespace) -> bool:
        return bool(vars(args)[flag]) and rows_negative(payload, args)

    return check


def always_negative(_payload: object, _args: argparse.Namespace) -> bool:
    """A partial answer: recorded, but never reported as success."""
    return True


def _bound(args: argparse.Namespace, fields: tuple[Field, ...]) -> dict[str, object]:
    values = vars(args)
    bound: dict[str, object] = {}
    for field in fields:
        if isinstance(field, str):
            for name in field.split():
                bound[name] = values[name]
        elif len(field) == 2:
            bound[field[0]] = values[field[1]]
        else:
            bound[field[0]] = field[2](values[field[1]])
    return bound


def _positional(args: argparse.Namespace, names: str) -> tuple[object, ...]:
    """Positional argument attributes, declared space-separated."""
    values = vars(args)
    return tuple(values[name] for name in names.split())


def _handler(
    call: Callable[..., object],
    *,
    mutate: bool,
    positional: str,
    fields: tuple[Field, ...],
    negative: Negative | None,
) -> Handler:
    def handler(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
        head: tuple[object, ...] = (store, actor(settings)) if mutate else (store.conn,)
        payload = call(*head, *_positional(args, positional), **_bound(args, fields))
        return payload, 1 if negative is not None and negative(payload, args) else 0

    return handler


class _Options(TypedDict, total=False):
    positional: str
    fields: tuple[Field, ...]
    negative: Negative | None


def _declared(mutate: bool) -> Callable[..., Handler]:
    """A declared handler factory: write resolves the actor first,
    read passes the connection; both forward the declared bindings."""

    def declare(call: Callable[..., object], **options: Unpack[_Options]) -> Handler:
        return _handler(
            call,
            mutate=mutate,
            positional=options.get("positional", ""),
            fields=options.get("fields", ()),
            negative=options.get("negative"),
        )

    return declare


write = _declared(True)
read = _declared(False)


# A detail attachment: payload key, child call, and how the parent
# reaches it -- None for the code positionally, a parameter name for
# the code by keyword, (parameter, extras) for keyword plus literal
# filters, "@id"/"@raw_id"/"@record" for the fetched record itself,
# or ("@id", literal) for a child kind beside the record id.
Attachment = tuple[str, Callable[..., object], str | tuple[str, object] | None]


def detail(
    getter: Callable[..., dict[str, object]],
    *attachments: Attachment,
    getter_fields: tuple[Field, ...] = (),
    negative: Negative | None = None,
) -> Handler:
    """A show handler: fetch one record, attach its children, answer.

    Show commands all repeat that shape; the getter, the child
    lists in payload order, and any negative rule stay declared at
    the definition site.
    """

    def handler(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
        record = getter(store.conn, args.code, **_bound(args, getter_fields))
        for key, call, arg in attachments:
            if arg is None:
                record[key] = call(store.conn, args.code)
            elif isinstance(arg, str) and arg.startswith("@"):
                record[key] = call(store.conn, _record_arg(record, arg))
            elif isinstance(arg, str):
                record[key] = call(store.conn, **{arg: args.code})
            elif arg[0].startswith("@"):
                record[key] = call(store.conn, _record_arg(record, arg[0]), arg[1])
            else:
                extras = arg[1] if isinstance(arg[1], dict) else {}
                record[key] = call(store.conn, **{arg[0]: args.code}, **extras)
        return record, 1 if negative is not None and negative(record, args) else 0

    return handler


def _record_arg(record: dict[str, object], arg: str) -> object:
    if arg == "@id":
        return int(str(record["id"]))
    if arg == "@raw_id":
        return record["id"]
    return record
