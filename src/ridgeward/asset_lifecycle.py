"""Asset lifecycle: retirement, disposal, and return to service.

assets registers and values the capital stock; this module
ends or restores its service. Retirement freezes the book
value disposal is measured against, an open recall blocks
both exits, and returning to service is earned, never declared
over a quarantined asset."""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.asset_reports import open_recall_codes
from ridgeward.assets import get_asset
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store


def retire_asset(
    store: Store, actor: str, code: str, *, reason: str, retired_on: str | None = None
) -> dict[str, object]:
    clean_reason = validation.require_text(reason, "reason", max_length=500)
    retired = timeutil.parse_date(retired_on, "retired_on") if retired_on else timeutil.today_utc()
    if retired > timeutil.today_utc():
        raise ValidationError("retired_on must not be in the future", code="date_in_future")
    with store.write_transaction():
        asset = get_asset(store.conn, code, as_of=timeutil.format_date(retired))
        if asset["status"] in ("retired", "disposed"):
            raise ConflictError(
                f"asset {asset['code']} is already {asset['status']}", code="asset_not_active"
            )
        blocking = open_recall_codes(store.conn, records.record_id(asset))
        if blocking:
            raise ConflictError(
                f"asset {asset['code']} is quarantined under open recall "
                f"{', '.join(blocking)} and cannot retire",
                code="asset_under_open_recall",
            )
        store.execute_audited(
            actor,
            "retire",
            "asset",
            records.record_id(asset),
            "UPDATE assets SET status = 'retired', retired_on = ?, retirement_reason = ?, "
            "updated_at = ? WHERE id = ?",
            (timeutil.format_date(retired), clean_reason, timeutil.now_stamp(), asset["id"]),
            {"code": asset["code"], "reason": clean_reason},
        )
    return get_asset(store.conn, code)


def dispose_asset(
    store: Store,
    actor: str,
    code: str,
    *,
    proceeds_cents: int,
    disposed_on: str | None = None,
) -> dict[str, object]:
    proceeds = validation.require_int(
        proceeds_cents, "proceeds_cents", minimum=0, maximum=vocab.MAX_ASSET_COST_CENTS
    )
    disposed = (
        timeutil.parse_date(disposed_on, "disposed_on") if disposed_on else timeutil.today_utc()
    )
    if disposed > timeutil.today_utc():
        raise ValidationError("disposed_on must not be in the future", code="date_in_future")
    with store.write_transaction():
        asset = get_asset(store.conn, code)
        if asset["status"] != "retired":
            raise ConflictError(
                f"asset {asset['code']} is {asset['status']}; retire it before disposal",
                code="asset_not_retired",
            )
        if disposed < timeutil.parse_stored_date(str(asset["retired_on"])):
            raise ValidationError(
                f"disposed_on {timeutil.format_date(disposed)} is before retirement "
                f"{asset['retired_on']}",
                code="date_before_retirement",
            )
        gain_loss = proceeds - int(str(asset["book_value_cents"]))
        store.execute_audited(
            actor,
            "dispose",
            "asset",
            records.record_id(asset),
            "UPDATE assets SET status = 'disposed', disposed_on = ?, "
            "disposal_proceeds_cents = ?, gain_loss_cents = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_date(disposed),
                proceeds,
                gain_loss,
                timeutil.now_stamp(),
                asset["id"],
            ),
            {"code": asset["code"], "proceeds_cents": proceeds, "gain_loss_cents": gain_loss},
        )
    return get_asset(store.conn, code)


def return_to_service(store: Store, actor: str, code: str) -> dict[str, object]:
    with store.write_transaction():
        asset = get_asset(store.conn, code)
        records.require_status(asset, "quarantined", "asset", "asset_not_quarantined")
        blocking = open_recall_codes(store.conn, records.record_id(asset))
        if blocking:
            raise ConflictError(
                f"asset {asset['code']} cannot return while recall "
                f"{', '.join(blocking)} is uncleared",
                code="asset_under_open_recall",
            )
        store.execute_audited(
            actor,
            "return_to_service",
            "asset",
            records.record_id(asset),
            "UPDATE assets SET status = 'in_service', updated_at = ? WHERE id = ?",
            (timeutil.now_stamp(), asset["id"]),
            {"code": asset["code"]},
        )
    return get_asset(store.conn, code)
