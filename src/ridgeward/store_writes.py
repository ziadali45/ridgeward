"""Audited write mechanics for the store.

Every create or update path pairs its SQL with an audit row;
the pairing shapes (insert-and-audit, stamped tails, register
creates) live here as a mixin so ``store`` itself owns only
connection, migration, authorization, and transaction
boundaries. Call sites still state their literal SQL, values,
and detail; only the pairing is shared.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ridgeward import timeutil


class AuditedWrites:
    """Insert/update-plus-audit pairings, mixed into ``Store``.

    The host provides the open connection and the audit call
    itself (with its actor check); this class never opens,
    commits, or authorizes anything on its own.
    """

    @property
    def conn(self) -> sqlite3.Connection:
        raise NotImplementedError

    def audit(
        self,
        actor: str,
        action: str,
        entity: str,
        entity_id: int | None,
        detail: dict[str, object] | None = None,
    ) -> None:
        raise NotImplementedError

    def insert_audited(
        self,
        actor: str,
        action: str,
        entity: str,
        sql: str,
        values: tuple[object, ...],
        detail: dict[str, object] | Callable[[int], dict[str, object]] | None = None,
        *,
        entity_id: int | None = None,
    ) -> int:
        """Insert one row and audit it as a single mechanics step.

        Every create path used to repeat insert-then-audit with the
        ids threaded between them; the literal SQL, values, and
        detail stay explicit at the call site, only the pairing
        lives here. The audit names the new row unless the caller
        states the parent entity it belongs to, and the detail may
        be a function of the new id when the audit names it. Runs
        inside the caller's write transaction.
        """
        cursor = self.conn.execute(sql, values)
        new_id = int(cursor.lastrowid or 0)
        resolved = detail(new_id) if callable(detail) else detail
        self.audit(actor, action, entity, new_id if entity_id is None else entity_id, resolved)
        return new_id

    def execute_audited(
        self,
        actor: str,
        action: str,
        entity: str,
        entity_id: int | None,
        sql: str,
        values: tuple[object, ...] = (),
        detail: dict[str, object] | None = None,
    ) -> None:
        """Run one update and audit it as a single mechanics step.

        The update counterpart of ``insert_audited``: domain writes
        that moved a row and then audited the move state the SQL,
        values, and detail once, in one call. Runs inside the
        caller's write transaction.
        """
        self.conn.execute(sql, values)
        self.audit(actor, action, entity, entity_id, detail)

    def insert_and_update(
        self,
        actor: str,
        action: str,
        entity: str,
        entity_id: int | None,
        insert_sql: str,
        insert_values: tuple[object, ...],
        update_sql: str,
        update_values: tuple[object, ...] = (),
        detail: dict[str, object] | Callable[[int], dict[str, object]] | None = None,
    ) -> int:
        """Insert a child row and audited-update its parent as one step.

        Child records that move their parent -- a closure closing
        its zone, a payment settling its invoice, a movement
        moving stock -- used to repeat insert-then-audited-update
        with the ids threaded between them. The literal SQL,
        values, and detail stay explicit at the call site; the
        audit names the new row unless the caller states the
        parent entity it belongs to, and the detail may be a
        function of the new id when the audit names it. Runs
        inside the caller's write
        transaction.
        """
        cursor = self.conn.execute(insert_sql, insert_values)
        new_id = int(cursor.lastrowid or 0)
        resolved_id = new_id if entity_id is None else entity_id
        resolved_detail = detail(new_id) if callable(detail) else detail
        self.execute_audited(
            actor, action, entity, resolved_id, update_sql, update_values, resolved_detail
        )
        return new_id

    def update_stamped(
        self,
        actor: str,
        action: str,
        entity: str,
        entity_id: int,
        sql: str,
        values: tuple[object, ...],
        detail: dict[str, object] | None = None,
        *,
        stamp: str | None = None,
    ) -> None:
        """Run one audited update stamping ``updated_at`` for its row.

        Most updates end the same way: domain values, then the
        stamp and the row id for ``updated_at = ? WHERE id = ?``.
        Call sites state the SQL and domain values; the stamp/id
        tail lives here. A caller that reuses its stamp passes
        it in. Runs inside the caller's write transaction.
        """
        moment = stamp if stamp is not None else timeutil.now_stamp()
        self.execute_audited(
            actor, action, entity, entity_id, sql, (*values, moment, entity_id), detail
        )

    def insert_register(
        self,
        actor: str,
        entity: str,
        sql: str,
        values: tuple[object, ...],
        code: str,
    ) -> int:
        """Insert one coded register row and audit its creation.

        Every register create ends the same way: notes, then equal
        created/updated stamps, audited as ``create`` with the code
        as detail. Call sites state entity, SQL (ending ``notes,
        created_at, updated_at)``), domain values, and the code;
        the shared tail lives here. Runs inside the caller's write
        transaction.
        """
        return self.insert_stamped(actor, "create", entity, sql, values, {"code": code})

    def insert_stamped(
        self,
        actor: str,
        action: str,
        entity: str,
        sql: str,
        values: tuple[object, ...],
        detail: dict[str, object] | Callable[[int], dict[str, object]] | None = None,
        *,
        stamp: str | None = None,
        entity_id: int | None = None,
    ) -> int:
        """Insert one row with equal created/updated stamps, audited.

        Most creates end the same way: domain values, then the
        same stamp for ``created_at`` and ``updated_at``. Call
        sites state entity, SQL (ending ``created_at,
        updated_at)``), domain values, and detail; the stamp
        tail lives here. A caller that reuses its stamp for
        child rows passes it in. Runs inside the caller's
        write transaction.
        """
        moment = stamp if stamp is not None else timeutil.now_stamp()
        return self.insert_audited(
            actor, action, entity, sql, (*values, moment, moment), detail, entity_id=entity_id
        )
