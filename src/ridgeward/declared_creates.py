"""Declared coded-register creation shared by catalogue areas."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ridgeward import dining_common as dc
from ridgeward import records
from ridgeward.declared_updates import update_factory, updater
from ridgeward.store import Store

__all__ = [
    "creator",
    "declared_creator",
    "parent_prepare",
    "update_factory",
    "updater",
]

_REQUIRED = object()


def parent_prepare(
    getter: Callable[[sqlite3.Connection, str], dict[str, object]],
    code_field: str,
    id_field: str,
    *,
    optional: bool = False,
) -> Callable[[Store, dict[str, object]], None]:
    """Resolve one declared parent code to its id column.

    A required parent must exist; an optional one leaves the
    column null when no code was stated.
    """

    def prepare(store: Store, cleaned: dict[str, object]) -> None:
        code = cleaned.get(code_field)
        cleaned[id_field] = (
            records.record_id(getter(store.conn, str(code))) if code or not optional else None
        )

    return prepare


def _clean_declared_fields(
    specs: list[tuple[str, object, object]],
    kw: dict[str, object],
    midcheck: tuple[str, Callable[[dict[str, object]], None]] | None,
) -> dict[str, object]:
    """Clean declared create fields in stated order, defaults applied.

    A tuple cleaner is a vocabulary set; a missing required field
    is a TypeError, matching the generated creator's signature.
    """
    cleaned: dict[str, object] = {}
    for name, cleaner, default in specs:
        if name not in kw:
            if default is _REQUIRED:
                raise TypeError(f"missing create field: {name}")
            kw[name] = default() if callable(default) else default
        raw = kw[name]
        if isinstance(cleaner, tuple):
            cleaned[name] = dc.clean_set(raw if isinstance(raw, tuple) else (), name, cleaner)
        elif cleaner is None:
            cleaned[name] = raw
        else:
            cleaned[name] = cleaner(raw)  # type: ignore[operator]
        if midcheck is not None and midcheck[0] == name:
            midcheck[1](cleaned)
    return cleaned


def declared_creator(
    getter: Callable[[sqlite3.Connection, str], dict[str, object]],
    fields: tuple[tuple[object, ...], ...],
    columns: str,
    insert: Callable[[Store, str, dict[str, object], tuple[object, ...]], None],
    *,
    literals: dict[str, object] | None = None,
    midcheck: tuple[str, Callable[[dict[str, object]], None]] | None = None,
    prepare: Callable[[Store, dict[str, object]], None] | None = None,
    view: Callable[[Store, dict[str, object]], dict[str, object]] | None = None,
) -> Callable[..., dict[str, object]]:
    """Build one coded creation from its field declaration.

    Fields clean in stated order -- a tuple cleaner is a
    vocabulary set -- then prepare resolves parents inside the
    transaction and states their column values before insert.
    """
    specs = [(str(spec[0]), spec[1], spec[2] if len(spec) > 2 else _REQUIRED) for spec in fields]

    def create(store: Store, actor: str, **kw: object) -> dict[str, object]:
        unknown = set(kw) - {name for name, _c, _d in specs}
        if unknown:
            raise TypeError(f"unexpected create field(s): {', '.join(sorted(unknown))}")
        cleaned = _clean_declared_fields(specs, kw, midcheck)
        with store.write_transaction():
            if prepare is not None:
                prepare(store, cleaned)
            insert(
                store,
                actor,
                cleaned,
                tuple(
                    cleaned[column] for column in columns.split() if column not in (literals or {})
                ),
            )
        if view is not None:
            return view(store, cleaned)
        return getter(store.conn, str(cleaned["code"]))

    return create


def creator(
    table: str,
    entity: str,
    label: str,
    duplicate_code: str,
    getter: Callable[[sqlite3.Connection, str], dict[str, object]],
    fields: tuple[tuple[object, ...], ...],
    columns: str,
    **options: object,
) -> Callable[..., dict[str, object]]:
    """A declared creation inserting through create_coded."""
    literals = options.pop("literals", None)
    detail = options.pop("detail", None)

    def insert(
        store: Store, actor: str, cleaned: dict[str, object], values: tuple[object, ...]
    ) -> None:
        dc.create_coded(
            store,
            actor,
            table,
            entity,
            label,
            duplicate_code,
            str(cleaned["code"]),
            columns,
            values,
            literals if isinstance(literals, dict) else None,
            detail(cleaned) if callable(detail) else None,
        )

    return declared_creator(
        getter,
        fields,
        columns,
        insert,
        literals=literals if isinstance(literals, dict) else None,
        **options,  # type: ignore[arg-type]
    )
