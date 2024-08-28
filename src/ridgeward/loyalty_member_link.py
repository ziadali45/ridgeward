"""Linking a ticket pass to a loyalty member account.

Split from ``loyalty_members``, which keeps enrolment,
listing, and status moves. The linked pass must exist, be
active, and belong to no other account, so the link is
earned rather than typed; clearing it is explicit, and a
closed account links nothing.
"""

from __future__ import annotations

from ridgeward import timeutil
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.loyalty_members import _validate_pass_link, get_member, member_view
from ridgeward.store import Store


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
        raise ValidationError("state exactly one of --pass or --clear", code="invalid_pass_link")
    with store.write_transaction():
        member = get_member(store.conn, member_code)
        if member["status"] == "closed":
            raise ConflictError(
                f"loyalty member {member['code']} is closed and links no pass",
                code="loyalty_member_not_active",
            )
        linked = (
            None if clear else _validate_pass_link(store.conn, str(pass_code), str(member["code"]))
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
