"""Stem register mechanics shared by the catalogue areas.

Areas whose registers share a naming shape state their prefix
once; creation, status moves, and corrections then follow one
audited shape instead of a copy per register.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping

from ridgeward import dining_common as dc
from ridgeward import members, records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store


def audit_status(
    store: Store,
    actor: str,
    *,
    record: dict[str, object],
    table: str,
    entity: str,
    status: str,
    reason: str,
    extra: dict[str, object] | None = None,
) -> None:
    """Move one coded row's status and reason, audited with actor.

    The table name comes only from literal call sites in the tour
    modules; every value travels as a bound parameter. Runs inside
    the caller's write transaction, so a departure cancellation
    and the booking refunds it cascades into commit together.
    """
    store.conn.execute(
        f"UPDATE {table} SET status = ?, status_reason = ?, updated_at = ? WHERE id = ?",
        (status, reason, timeutil.now_stamp(), record["id"]),
    )
    detail: dict[str, object] = {
        "code": record["code"],
        "from": record["status"],
        "to": status,
        "reason": reason,
    }
    detail.update(extra or {})
    store.audit(actor, "status", entity, int(str(record["id"])), detail)


class StemRegisters:
    """Register mechanics for one area, bound to its naming shape.

    Areas whose registers share the table/entity/label naming
    shape state only their prefix once -- spa rooms, banquet
    spaces, loyalty tiers -- and call sites state only the
    stem, the literal SQL, and the values, inside their write
    transaction. An area with irregular plurals (lodge
    properties, rate seasons) passes its stem table instead,
    and one whose duplicate codes carry the prefix (loyalty)
    states that template. The update half is the shape every
    register correction shares: field updates audited against
    the pre-update row, then a transition-checked status move
    stating its reason; restating the current status with no
    field change is a no-op refusal.
    """

    def __init__(
        self,
        prefix: str,
        *,
        duplicate: str = "duplicate_{stem}_code",
        stems: Mapping[str, tuple[str, str, str]] | None = None,
    ) -> None:
        self._prefix = prefix
        self._duplicate = duplicate
        self._stems = stems

    def _names(self, stem: str) -> tuple[str, str, str]:
        if self._stems is not None:
            return self._stems[stem]
        prefix = self._prefix
        return f"{prefix}_{stem}s", f"{prefix}_{stem}", f"{prefix} {stem}"

    def register(
        self,
        store: Store,
        actor: str,
        stem: str,
        code: str,
        columns: str,
        values: tuple[object, ...],
        literals: dict[str, object] | None = None,
    ) -> None:
        table, entity, label = self._names(stem)
        dc.create_coded(
            store,
            actor,
            table=table,
            entity=entity,
            label=label,
            duplicate_code=self._duplicate.format(stem=stem),
            code=code,
            columns=columns,
            values=values,
            literals=literals,
        )

    def move_status(
        self,
        store: Store,
        actor: str,
        stem: str,
        record: dict[str, object],
        status: str,
        reason: str,
        extra: dict[str, object] | None = None,
    ) -> None:
        table, entity, _label = self._names(stem)
        audit_status(
            store,
            actor,
            table=table,
            entity=entity,
            record=record,
            status=status,
            reason=reason,
            extra=extra,
        )

    def apply_register_update(
        self,
        store: Store,
        actor: str,
        stem: str,
        record: dict[str, object],
        updates: dict[str, object],
        *,
        status: str | None,
        reason: str,
        transitions: Mapping[str, tuple[str, ...]],
        label: str,
        before_move: Callable[[], None] | None = None,
    ) -> None:
        if status is None and not updates:
            raise ValidationError("nothing to update", code="no_changes")
        if updates:
            table, entity, _label = self._names(stem)
            dc.apply_updates(
                store, actor, table=table, entity=entity, record=record, updates=updates
            )
        if status is not None and status != record["status"]:
            records.require_transition(transitions, record, status, label)
            if before_move is not None:
                before_move()
            self.move_status(store, actor, stem, record, status, reason)
        elif status is not None and not updates:
            raise ValidationError("nothing to update", code="no_changes")

    def apply_inline_update(
        self,
        store: Store,
        actor: str,
        stem: str,
        record: dict[str, object],
        updates: dict[str, object],
        *,
        transitions: Mapping[str, tuple[str, ...]],
        label: str,
    ) -> None:
        # No separate status command or reason: the status is one
        # corrected field among the rest, transition-checked
        # before the audited update lands it.
        new_status = updates.get("status")
        if isinstance(new_status, str) and new_status != record["status"]:
            records.require_transition(transitions, record, new_status, label)
        table, entity, _label = self._names(stem)
        dc.apply_updates(store, actor, table=table, entity=entity, record=record, updates=updates)

    def updater(
        self,
        stem: str,
        getter: Callable[[sqlite3.Connection, str], dict[str, object]],
        fields: tuple[tuple[str, validation.Cleaner], ...],
        transitions: Mapping[str, tuple[str, ...]],
        label: str,
        *,
        status_spec: tuple[tuple[str, ...], tuple[str, ...], str] | None = None,
        set_fields: tuple[tuple[str, tuple[str, ...]], ...] = (),
        guard: Callable[[Store, dict[str, object], dict[str, object], dict[str, object]], None]
        | None = None,
        precheck: Callable[[dict[str, object]], None] | None = None,
        before_move: Callable[[Store, dict[str, object], dict[str, object]], Callable[[], None]]
        | None = None,
        extra_defaults: dict[str, object] | None = None,
    ) -> Callable[..., dict[str, object]]:
        """Build one register correction from its field declaration.

        Fields clean through collect_updates in stated order, set
        fields through the vocabulary set cleaner, and status
        either rides inline among the fields or moves separately
        with its reason rule. Guards run inside the transaction
        against the pre-update record.
        """
        extras = extra_defaults or {}

        def update(store: Store, actor: str, code: str, **kw: object) -> dict[str, object]:
            allowed = {name for name, _ in fields} | {name for name, _ in set_fields} | set(extras)
            if status_spec is not None:
                allowed |= {"status", "reason"}
            unknown = set(kw) - allowed
            if unknown:
                raise TypeError(f"unexpected update field(s): {', '.join(sorted(unknown))}")
            values = {**extras, **kw}
            if precheck is not None:
                precheck(values)
            clean_status: str | None = None
            clean_reason = ""
            if status_spec is not None:
                statuses, required_for, action = status_spec
                raw_status = values.get("status")
                raw_reason = values.get("reason")
                clean_status, clean_reason = dc.status_reason(
                    raw_status if isinstance(raw_status, str) else None,
                    statuses,
                    raw_reason if isinstance(raw_reason, str) else None,
                    required_for=required_for,
                    action=action,
                )
            updates = validation.collect_updates(
                *((name, values.get(name), cleaner) for name, cleaner in fields)
            )
            for name, choices in set_fields:
                raw_set = values.get(name)
                if raw_set is not None:
                    updates[name] = dc.clean_set(
                        raw_set if isinstance(raw_set, tuple) else (), name, choices
                    )
            with store.write_transaction():
                record = getter(store.conn, code)
                for name, _choices in set_fields:
                    record = dc.comparable_set(record, name)
                if guard is not None:
                    guard(store, record, updates, {**values, "status": clean_status})
                if status_spec is None:
                    self.apply_inline_update(
                        store,
                        actor,
                        stem,
                        record,
                        updates,
                        transitions=transitions,
                        label=label,
                    )
                else:
                    self.apply_register_update(
                        store,
                        actor,
                        stem,
                        record,
                        updates,
                        status=clean_status,
                        reason=clean_reason,
                        transitions=transitions,
                        label=label,
                        before_move=(before_move(store, record, values) if before_move else None),
                    )
            return getter(store.conn, code)

        return update

    def creator(
        self,
        stem: str,
        getter: Callable[[sqlite3.Connection, str], dict[str, object]],
        fields: tuple[tuple[object, ...], ...],
        columns: str,
        *,
        literals: dict[str, object] | None = None,
        midcheck: tuple[str, Callable[[dict[str, object]], None]] | None = None,
        prepare: Callable[[Store, dict[str, object]], None] | None = None,
        view: Callable[[Store, dict[str, object]], dict[str, object]] | None = None,
    ) -> Callable[..., dict[str, object]]:
        """Build one register creation from its field declaration.

        Fields clean in stated order -- a tuple cleaner is a
        vocabulary set -- then prepare resolves parents inside
        the transaction and states their column values.
        """
        specs = [
            (str(spec[0]), spec[1], spec[2] if len(spec) > 2 else _REQUIRED) for spec in fields
        ]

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
                    cleaned[name] = dc.clean_set(
                        raw if isinstance(raw, tuple) else (), name, cleaner
                    )
                elif cleaner is None:
                    cleaned[name] = raw
                else:
                    cleaned[name] = cleaner(raw)  # type: ignore[operator]
                if midcheck is not None and midcheck[0] == name:
                    midcheck[1](cleaned)
            with store.write_transaction():
                if prepare is not None:
                    prepare(store, cleaned)
                self.register(
                    store,
                    actor,
                    stem,
                    str(cleaned["code"]),
                    columns=columns,
                    literals=literals,
                    values=tuple(
                        cleaned[column]
                        for column in columns.split()
                        if column not in (literals or {})
                    ),
                )
            if view is not None:
                return view(store, cleaned)
            return getter(store.conn, str(cleaned["code"]))

        return create


_REQUIRED = object()


def unique_member(
    table: str, label: str, error_code: str, duplicate_code: str, role: str
) -> Callable[[Store, dict[str, object]], None]:
    """Prepare step linking one active member, once per register."""

    def prepare(store: Store, cleaned: dict[str, object]) -> None:
        member = members.active_member(
            store.conn, str(cleaned["member_code"]), label, error_code=error_code
        )
        existing = store.conn.execute(
            f"SELECT code FROM {table} WHERE member_id = ?", (records.record_id(member),)
        ).fetchone()
        if existing is not None:
            raise ConflictError(
                f"member {member['code']} is already {role} {existing['code']}",
                code=duplicate_code,
            )
        cleaned["member_id"] = records.record_id(member)

    return prepare
