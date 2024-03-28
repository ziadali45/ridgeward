"""Store, migration, and transaction-boundary behaviour."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from conftest import TEST_SECRET
from ridgeward import audit, auth, members
from ridgeward.errors import DatabaseNotInitializedError, EnvironmentError_
from ridgeward.migrations import MIGRATIONS, SCHEMA_VERSION
from ridgeward.store import Store
from ridgeward.store_migrations import split_statements


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    opened = Store(tmp_path / "ridgeward.db").open(create=True)
    auth.bootstrap(opened, "dispatch", TEST_SECRET)
    yield opened
    opened.close()


def test_migrations_are_contiguous() -> None:
    versions = [version for version, _ in MIGRATIONS]
    assert versions == list(range(1, SCHEMA_VERSION + 1))


def test_open_creates_and_migrates(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "ridgeward.db"
    with Store(db_path).open(create=True) as store:
        assert store.schema_version() == SCHEMA_VERSION
        tables = {
            row["name"]
            for row in store.conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert {"members", "shifts", "incidents", "equipment", "closures"} <= tables
    # Reopening an existing database does not re-run migrations.
    with Store(db_path).open() as store:
        assert store.schema_version() == SCHEMA_VERSION


def test_open_missing_database_refused(tmp_path: Path) -> None:
    with pytest.raises(DatabaseNotInitializedError) as excinfo:
        Store(tmp_path / "missing.db").open()
    assert excinfo.value.exit_code == 2
    assert "ridgeward init" in excinfo.value.message


def test_open_foreign_database_refused(tmp_path: Path) -> None:
    foreign = tmp_path / "foreign.db"
    conn = sqlite3.connect(foreign)
    conn.execute("CREATE TABLE something (id INTEGER)")
    conn.commit()
    conn.close()
    with pytest.raises(DatabaseNotInitializedError):
        Store(foreign).open()


def test_write_transaction_rolls_back_on_error(store: Store) -> None:
    with pytest.raises(RuntimeError), store.write_transaction():
        store.conn.execute(
            "INSERT INTO zones(code, name, kind, created_at, updated_at) "
            "VALUES ('T-01', 'Zone', 'trail', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        raise RuntimeError("boom")
    count = store.conn.execute("SELECT COUNT(*) AS n FROM zones").fetchone()["n"]
    assert count == 0


def test_nested_write_transaction_joins_outer(store: Store) -> None:
    with pytest.raises(RuntimeError), store.write_transaction():
        members.create_member(
            store, "dispatch", code="M-01", name="Ana", role="lead", joined_on="2024-11-01"
        )
        raise RuntimeError("outer failure must roll back the inner write")
    count = store.conn.execute("SELECT COUNT(*) AS n FROM members").fetchone()["n"]
    assert count == 0
    entities = [row["entity"] for row in audit.list_audit(store.conn)]
    assert entities == ["actor_credential"]


def test_unopened_store_refused(tmp_path: Path) -> None:
    store = Store(tmp_path / "x.db")
    with pytest.raises(EnvironmentError_):
        _ = store.conn


def test_split_statements_keeps_semicolons_inside_literals() -> None:
    sql = "CREATE TABLE t (note TEXT DEFAULT 'a;\nb');\nINSERT INTO t VALUES ('x;y');\n"
    statements = split_statements(sql)
    assert len(statements) == 2
    assert "'a;\nb'" in statements[0]
    assert statements[1].startswith("INSERT INTO t")


def test_split_statements_returns_trailing_fragment() -> None:
    assert split_statements("SELECT 1") == ["SELECT 1"]
    assert split_statements("  \n") == []
