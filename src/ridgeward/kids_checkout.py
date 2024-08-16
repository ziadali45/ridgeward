"""Kids club check-out: authorised release and late settlement.

Split from ``kids_attendance``, which keeps check-in and the
attendance list. Only the guardian or an active authorised
pickup may collect, and the exact minutes present and late
fee per started 15 minutes settle on the row in the same
transaction as the release.
"""

from __future__ import annotations

from ridgeward.kids_attendance import _attendance_for, _get_attendance
from ridgeward.kids_common import ConflictError, ValidationError, clean_person, dc, timeutil
from ridgeward.kids_enrolments import get_enrolment
from ridgeward.kids_money import late_terms
from ridgeward.kids_pickups import authorised_pickup
from ridgeward.store import Store


def check_out(
    store: Store,
    actor: str,
    enrolment_code: str,
    *,
    pickup_name: str,
    at: str | None = None,
) -> dict[str, object]:
    """Release a child only to an authorised pickup, fee exact.

    The collector must be the guardian or hold an active pickup
    entry; a removed or unknown name is refused and the child
    stays present. Minutes present run check-in to check-out,
    and every started 15 minutes past the snapshotted session
    end settles at the snapshotted late rate.
    """
    collector = clean_person(pickup_name, "pickup_name")
    checked_out = dc.moment(at, "at")
    with store.write_transaction():
        enrolment = get_enrolment(store.conn, enrolment_code)
        row = _attendance_for(store.conn, int(str(enrolment["id"])))
        if row is None:
            raise ConflictError(
                f"enrolment {enrolment['code']} has not checked in",
                code="not_checked_in",
            )
        if row["status"] != "present":
            raise ConflictError(
                f"enrolment {enrolment['code']} has already checked out",
                code="already_checked_out",
            )
        authorised = authorised_pickup(store.conn, enrolment, collector)
        if authorised is None:
            raise ConflictError(
                f"{collector} is not authorised to collect {enrolment['child_name']} "
                f"on enrolment {enrolment['code']}",
                code="pickup_not_authorised",
            )
        checked_in = timeutil.parse_stored_datetime(str(row["checked_in_at"]))
        if checked_out < checked_in:
            raise ValidationError(
                "check-out time is before the check-in time", code="check_out_before_check_in"
            )
        if timeutil.format_date(checked_out.date()) != enrolment["session_date"]:
            raise ConflictError(
                f"check-out must fall on session {enrolment['session_date']}",
                code="session_date_mismatch",
            )
        minutes = int((checked_out - checked_in).total_seconds()) // 60
        terms = late_terms(
            int(str(enrolment["end_minute"])),
            int(str(enrolment["late_fee_cents"])),
            checked_out,
        )
        store.execute_audited(
            actor,
            "status",
            "kids_attendance",
            int(row["id"]),
            "UPDATE kids_attendance SET status = 'checked_out', checked_out_at = ?, "
            "pickup_name = ?, minutes_present = ?, late_minutes = ?, "
            "late_blocks = ?, late_fee_cents = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_datetime(checked_out),
                authorised,
                minutes,
                terms["late_minutes"],
                terms["late_blocks"],
                terms["late_fee_cents"],
                timeutil.now_stamp(),
                row["id"],
            ),
            {
                "enrolment": enrolment["code"],
                "from": "present",
                "to": "checked_out",
                "pickup_name": authorised,
                "minutes_present": minutes,
                **terms,
            },
        )
        attendance_pk = int(row["id"])
    return _get_attendance(store.conn, attendance_pk)
