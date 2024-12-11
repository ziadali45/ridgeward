"""Transaction boundaries, import atomicity, and seeded fuzz refusal paths."""

import random
import string

import pytest

from conftest import Cli
from ridgeward import (
    transfer,
    zones,
)
from ridgeward.cli import main
from ridgeward.errors import RidgewardError, ValidationError
from ridgeward.store import Store
from ridgeward.validation import require_code, require_email, require_int


def _garbage(rng: random.Random, length: int) -> str:
    alphabet = string.printable[:-6]
    return "".join(rng.choice(alphabet) for _ in range(length))


def test_outer_rollback_discards_nested_domain_writes_and_audit(store: Store) -> None:
    with pytest.raises(RuntimeError, match="injected"), store.write_transaction():
        zones.create_zone(store, "dispatch", code="T-01", name="North", kind="trail")
        raise RuntimeError("injected failure after the write")
    assert zones.list_zones(store.conn) == []
    # The bootstrap credential audit row predates the transaction;
    # the rolled-back zone write must leave no audit row of its own.
    audit_rows = store.conn.execute(
        "SELECT COUNT(*) AS n FROM audit_log WHERE entity = 'zone'"
    ).fetchone()
    assert audit_rows["n"] == 0


def test_failed_domain_rule_leaves_no_partial_rows(store: Store) -> None:
    zones.create_zone(store, "dispatch", code="T-01", name="North", kind="trail")
    with pytest.raises(RidgewardError) as excinfo:
        zones.create_zone(store, "dispatch", code="T-01", name="Copy", kind="trail")
    assert excinfo.value.code == "duplicate_zone_code"
    assert [row["code"] for row in zones.list_zones(store.conn)] == ["T-01"]
    # The store is still usable after the refused write.
    zones.create_zone(store, "dispatch", code="T-02", name="South", kind="bowl")
    assert len(zones.list_zones(store.conn)) == 2


def test_import_batch_with_every_row_bad_lands_nothing(store: Store) -> None:
    records = [
        {"code": "bad code!", "name": "X", "kind": "trail"},
        {"code": "T-01", "name": "Y", "kind": "not_a_kind"},
        {"code": "T-02", "name": "Z", "kind": "trail", "surprise": 1},
    ]
    result = transfer.import_records(store, "dispatch", "zones", records)
    assert result["imported"] == []
    assert result["imported_count"] == 0
    assert result["failed_count"] == 3
    failures = result["failures"]
    assert isinstance(failures, list)
    assert [entry["row"] for entry in failures] == [1, 2, 3]
    assert zones.list_zones(store.conn) == []


def test_import_duplicate_inside_one_batch_is_partial(store: Store) -> None:
    record = {"code": "T-01", "name": "North", "kind": "trail"}
    result = transfer.import_records(store, "dispatch", "zones", [record, dict(record)])
    assert result["imported"] == ["T-01"]
    assert result["failed_count"] == 1
    assert [row["code"] for row in zones.list_zones(store.conn)] == ["T-01"]


def test_seeded_fuzz_validation_never_crashes() -> None:
    rng = random.Random(20261224)
    for _ in range(400):
        text = _garbage(rng, rng.randrange(0, 40))
        for parser in (require_code, require_email):
            try:
                parser(text, "field")
            except ValidationError as exc:
                assert exc.exit_code == 2
                assert exc.code in {
                    "invalid_code",
                    "invalid_email",
                    "blank_field",
                    "field_too_long",
                    "missing_field",
                }
    for value in (True, False, 1.5, "12", None, [1], {"a": 1}):
        with pytest.raises(ValidationError) as excinfo:
            require_int(value, "amount_cents", minimum=1)  # type: ignore[arg-type]
        assert excinfo.value.code == "invalid_int"


def test_seeded_fuzz_import_payloads_fail_loudly() -> None:
    rng = random.Random(4242)
    for _ in range(120):
        text = _garbage(rng, rng.randrange(0, 120))
        for fmt in ("json", "csv"):
            try:
                rows = transfer.parse_import_payload(text, "zones", fmt)
            except RidgewardError as exc:
                assert exc.exit_code == 2
            else:
                assert isinstance(rows, list)
                assert all(isinstance(row, dict) for row in rows)


def test_seeded_fuzz_cli_input_never_tracebacks(
    cli: Cli, capsys: pytest.CaptureFixture[str]
) -> None:
    rng = random.Random(777)
    tokens = [
        "member",
        "zone",
        "add",
        "list",
        "--json",
        "--name",
        "T-01",
        "x",
        "--limit",
        "-3",
        "999999999999999999999",
        "--kind",
        "trail",
        "",
    ]
    for _ in range(60):
        argv = ["--db", str(cli.db_path), "--actor", "dispatch", "--json"]
        argv += [rng.choice(tokens) for _ in range(rng.randrange(1, 6))]
        try:
            code = main(argv)
        except SystemExit as exc:
            assert exc.code in (0, 2)
        else:
            assert code in (0, 1, 2)
        captured = capsys.readouterr()
        assert "Traceback" not in captured.err
