"""Loyalty member accounts: enrolment, pass link, status.

An account enrols with a name, optional email, enrolment date,
and optionally one linked ticket pass code: the pass must
exist, be active, and belong to no other loyalty account, so
the link is earned rather than typed. Tier and balance are
derived on every read from earn lots; no leaf accepts a tier.
Suspending freezes earning and redemption while the balance
stays on the books; closing is terminal and refused while
unexpired points remain on the closing date, so points are
never silently forfeited by an account move.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.loyalty_common import (
    account_state,
    account_states,
    apply_register_update,
    as_of_date,
    clean_name,
    clean_notes,
    num,
    register,
    require_reason,
    state_or_blank,
)
from ridgeward.store import Store
from ridgeward.vocab_loyalty import MEMBER_STATUSES, MEMBER_TRANSITIONS

_MEMBER_SELECT = (
    "SELECT m.*, "
    "(SELECT COUNT(*) FROM loyalty_earns e WHERE e.member_id = m.id "
    "AND e.status = 'posted') AS earns_count, "
    "(SELECT COUNT(*) FROM loyalty_redemptions r WHERE r.member_id = m.id "
    "AND r.status = 'completed') AS redemptions_count "
    "FROM loyalty_members m "
)
_MEMBER_FIELDS_TEXT = (
    "id code name email pass_code enrolled_on status status_reason "
    "earns_count redemptions_count notes"
)
_MEMBER_FIELDS: tuple[str, ...] = tuple(_MEMBER_FIELDS_TEXT.split())

get_member = records.code_getter(
    _MEMBER_SELECT + "WHERE m.code = ?",
    _MEMBER_FIELDS,
    "loyalty member",
    "loyalty_member_not_found",
)


def _validate_pass_link(
    conn: sqlite3.Connection, pass_code: str, exclude_member: str | None
) -> str:
    """A pass that may link: exists, active, and unclaimed."""
    clean = validation.require_code(pass_code, "pass code")
    row = conn.execute(
        "SELECT code, status FROM ticket_passes WHERE code = ?", (clean,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"no ticket pass with code {clean}", code="pass_not_found")
    if row["status"] != "active":
        raise ConflictError(
            f"ticket pass {clean} is {row['status']} and cannot link",
            code="pass_not_active",
        )
    holder = conn.execute(
        "SELECT code FROM loyalty_members WHERE pass_code = ? "
        "AND (? IS NULL OR code != ?)",
        (clean, exclude_member, exclude_member),
    ).fetchone()
    if holder is not None:
        raise ConflictError(
            f"ticket pass {clean} already links loyalty member {holder['code']}",
            code="pass_already_linked",
        )
    return clean


def create_member(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    email: str = "",
    pass_code: str | None = None,
    enrolled_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "member code")
    enrolled = (
        timeutil.parse_date(enrolled_on, "enrolled_on")
        if enrolled_on
        else timeutil.today_utc()
    )
    values_head = (
        clean_code,
        clean_name(name),
        validation.require_email(email),
    )
    with store.write_transaction():
        linked = (
            _validate_pass_link(store.conn, pass_code, None) if pass_code else None
        )
        register(
            store,
            actor,
            "member",
            clean_code,
            sql=(
                "INSERT INTO loyalty_members(code, name, email, pass_code, "
                "enrolled_on, status, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)"
            ),
            values=(
                *values_head,
                linked,
                timeutil.format_date(enrolled),
                clean_notes(notes),
            ),
        )
    return member_view(store.conn, clean_code, enrolled)


def member_view(
    conn: sqlite3.Connection, code: str, as_of: str | date | None = None
) -> dict[str, object]:
    """One account with derived tier and balance on a date."""
    member = get_member(conn, code)
    day = as_of_date(as_of) if isinstance(as_of, str) else (as_of or timeutil.today_utc())
    member.update(account_state(conn, int(str(member["id"])), day))
    member["as_of"] = timeutil.format_date(day)
    return member


def list_members(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    search: str | None = None,
    tier_code: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    """Accounts with derived figures, optionally one tier only."""
    day = as_of_date(as_of)
    rows = records.filtered_rows(
        conn,
        _MEMBER_SELECT,
        _MEMBER_FIELDS,
        (("m.status", validation.optional_choice(status, "status", MEMBER_STATUSES)),),
        search_pattern=validation.search_pattern(search),
        search_columns=("m.code", "m.name"),
        order_by="m.code",
    )
    states = account_states(conn, day)
    wanted_tier = (
        validation.require_code(tier_code, "tier code") if tier_code else None
    )
    members: list[dict[str, object]] = []
    for row in rows:
        row.update(state_or_blank(conn, states, int(str(row["id"]))))
        row["as_of"] = timeutil.format_date(day)
        if wanted_tier is None or row["tier_code"] == wanted_tier:
            members.append(row)
    return members


def update_member(
    store: Store,
    actor: str,
    member_code: str,
    *,
    name: str | None = None,
    email: str | None = None,
    status: str | None = None,
    reason: str | None = None,
    as_of: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct an account, suspend, reactivate, or close it.

    Closing checks the unexpired balance on ``as_of`` (today
    by default) inside the same transaction: a balance above
    zero refuses with its exact size.
    """
    clean_status = (
        validation.require_choice(status, "status", MEMBER_STATUSES) if status else None
    )
    clean_reason = (
        require_reason(reason, f"move a loyalty member to {clean_status}")
        if clean_status in ("suspended", "closed")
        else validation.optional_text(reason, "reason", max_length=300)
    )
    updates = validation.collect_updates(
        ("name", name, clean_name),
        ("email", email, validation.require_email),
        ("notes", notes, clean_notes),
    )
    day = as_of_date(as_of)
    with store.write_transaction():
        member = get_member(store.conn, member_code)
        if clean_status == "closed" and member["status"] != "closed":
            balance = num(account_state(store.conn, int(str(member["id"])), day),
                          "balance_points")
            if balance > 0:
                raise ConflictError(
                    f"loyalty member {member['code']} holds {balance} unexpired "
                    f"points on {day} and cannot close",
                    code="member_has_balance",
                )
        apply_register_update(
            store,
            actor,
            "member",
            member,
            updates,
            status=clean_status,
            reason=clean_reason,
            transitions=MEMBER_TRANSITIONS,
            label="loyalty member",
        )
    return member_view(store.conn, member_code, day)


def link_pass(
    store: Store,
    actor: str,
    member_code: str,
    *,
    pass_code: str | None = None,
    clear: bool = False,
) -> dict[str, object]:
    """Link one active pass to an account, or clear the link."""
    if clear == bool(pass_code):
        raise ValidationError(
            "state exactly one of --pass or --clear", code="invalid_pass_link"
        )
    with store.write_transaction():
        member = get_member(store.conn, member_code)
        if member["status"] == "closed":
            raise ConflictError(
                f"loyalty member {member['code']} is closed and links no pass",
                code="loyalty_member_not_active",
            )
        linked = (
            None
            if clear
            else _validate_pass_link(
                store.conn, str(pass_code), str(member["code"])
            )
        )
        if linked == member["pass_code"]:
            raise ValidationError(
                f"loyalty member {member['code']} already links {linked}",
                code="no_changes",
            )
        store.execute_audited(
            actor,
            "update",
            "loyalty_member",
            int(str(member["id"])),
            "UPDATE loyalty_members SET pass_code = ?, updated_at = ? WHERE id = ?",
            (linked, timeutil.now_stamp(), member["id"]),
            {"code": member["code"], "from": member["pass_code"], "to": linked},
        )
    return member_view(store.conn, member_code)
