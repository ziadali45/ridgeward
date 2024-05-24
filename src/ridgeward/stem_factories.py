"""Creator/updater factories for stem registers.

The declaration-driven half of the stem mechanics: an area
states a register's fields once and gets its creation and
correction callables, with status either riding inline among
the fields or moving separately under its reason rule. The
register/status/update mechanics themselves stay in
``stem_registers``; this mixin only builds callables over
them.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from ridgeward import dining_status, records, validation
from ridgeward.declared_creates import declared_creator, update_factory
from ridgeward.store import Store


class StemFactories:
    """Factory methods mixed into ``StemRegisters``.

    The host provides the register insert and the two update
    shapes; the factories bind one stem's declaration to them.
    """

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
        raise NotImplementedError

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
        raise NotImplementedError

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
        raise NotImplementedError

    def updater(
        self,
        stem: str,
        getter: Callable[[records.Connection, str], dict[str, object]],
        fields: tuple[tuple[str, validation.Cleaner], ...],
        transitions: Mapping[str, tuple[str, ...]],
        label: str,
        *,
        status_spec: tuple[tuple[str, ...], tuple[str, ...], str] | None = None,
        before_move: Callable[[Store, dict[str, object], dict[str, object]], Callable[[], None]]
        | None = None,
        **options: object,
    ) -> Callable[..., dict[str, object]]:
        """Build one register correction from its field declaration.

        Status either rides inline among the fields or moves
        separately with its reason rule; the remaining options
        state the shared field mechanics.
        """

        def before_collect(values: dict[str, object]) -> dict[str, object]:
            if status_spec is None:
                return {}
            statuses, required_for, action = status_spec
            raw_status = values.get("status")
            raw_reason = values.get("reason")
            clean_status, clean_reason = dining_status.status_reason(
                raw_status if isinstance(raw_status, str) else None,
                statuses,
                raw_reason if isinstance(raw_reason, str) else None,
                required_for=required_for,
                action=action,
            )
            return {"status": clean_status, "reason": clean_reason}

        def apply(
            store: Store,
            actor: str,
            record: dict[str, object],
            updates: dict[str, object],
            values: dict[str, object],
            state: dict[str, object],
        ) -> None:
            if status_spec is None:
                self.apply_inline_update(
                    store, actor, stem, record, updates, transitions=transitions, label=label
                )
            else:
                clean_status = state["status"]
                self.apply_register_update(
                    store,
                    actor,
                    stem,
                    record,
                    updates,
                    status=clean_status if isinstance(clean_status, str) else None,
                    reason=str(state["reason"]),
                    transitions=transitions,
                    label=label,
                    before_move=(before_move(store, record, values) if before_move else None),
                )

        return update_factory(
            getter,
            fields,
            extra_allowed=("status", "reason") if status_spec is not None else (),
            before_collect=before_collect,
            apply=apply,
            **options,  # type: ignore[arg-type]
        )

    def creator(
        self,
        stem: str,
        getter: Callable[[records.Connection, str], dict[str, object]],
        fields: tuple[tuple[object, ...], ...],
        columns: str,
        **options: object,
    ) -> Callable[..., dict[str, object]]:
        """Build one register creation from its field declaration."""
        literals = options.get("literals")

        def insert(
            store: Store, actor: str, cleaned: dict[str, object], values: tuple[object, ...]
        ) -> None:
            self.register(
                store,
                actor,
                stem,
                str(cleaned["code"]),
                columns=columns,
                literals=literals if isinstance(literals, dict) else None,
                values=values,
            )

        return declared_creator(getter, fields, columns, insert, **options)  # type: ignore[arg-type]
