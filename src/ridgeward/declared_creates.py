"""Declared coded-register creation shared by catalogue areas."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.store import Store

_REQUIRED = object()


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


def updater(
    table: str,
    entity: str,
    getter: Callable[[records.Connection, str], dict[str, object]],
    fields: tuple[tuple[str, validation.Cleaner], ...],
    *,
    transitions: Mapping[str, tuple[str, ...]] | None = None,
    label: str = "",
    set_fields: tuple[tuple[str, tuple[str, ...]], ...] = (),
    nonempty_sets: bool = False,
    guard: Callable[[Store, dict[str, object], dict[str, object], dict[str, object]], None]
    | None = None,
    precheck: Callable[[dict[str, object]], None] | None = None,
    transform: Callable[[Store, dict[str, object]], dict[str, object]] | None = None,
    extra_defaults: dict[str, object] | None = None,
) -> Callable[..., dict[str, object]]:
    """Build one register correction from its field declaration.

    Fields clean through collect_updates in stated order; an
    inline status is transition-checked before the audited
    update, and guards run inside the transaction.
    """
    extras = extra_defaults or {}

    def update(store: Store, actor: str, code: str, **kw: object) -> dict[str, object]:
        allowed = {name for name, _ in fields} | {name for name, _ in set_fields} | set(extras)
        unknown = set(kw) - allowed
        if unknown:
            raise TypeError(f"unexpected update field(s): {', '.join(sorted(unknown))}")
        values = {**extras, **kw}
        if precheck is not None:
            precheck(values)
        updates = validation.collect_updates(
            *((name, values.get(name), cleaner) for name, cleaner in fields)
        )
        for name, choices in set_fields:
            raw_set = values.get(name)
            if raw_set is not None and (raw_set or not nonempty_sets):
                updates[name] = dc.clean_set(
                    raw_set if isinstance(raw_set, tuple) else (), name, choices
                )
        with store.write_transaction():
            record = getter(store.conn, code)
            for name, _choices in set_fields:
                record = dc.comparable_set(record, name)
            if transform is not None:
                record = transform(store, record)
            if guard is not None:
                guard(store, record, updates, values)
            new_status = updates.get("status")
            if (
                transitions is not None
                and isinstance(new_status, str)
                and new_status != record["status"]
            ):
                records.require_transition(transitions, record, new_status, label)
            dc.apply_updates(store, actor, table, entity, record, updates)
        return getter(store.conn, code)

    return update
