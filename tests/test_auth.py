"""Fail-closed actor authentication and role authorization.

Bootstrap creates the first admin; before that, mutations are
refused. After it, mutations need an authenticated actor with a
mutating role, secrets travel only through the environment, and
credential management is admin-only.
"""

import json
from pathlib import Path

import pytest

from conftest import TEST_SECRET, Cli, answer
from ridgeward import auth, auth_secrets, zones
from ridgeward.errors import RidgewardError
from ridgeward.store import Store


@pytest.fixture()
def fresh(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Cli:
    runner = Cli(tmp_path / "fresh.db", capsys)
    code, _, err = runner.run("init")
    assert code == 0, err
    return runner


def _zone_add(cli: Cli, code: str = "T-01", actor: str = "dispatch") -> tuple[int, object, str]:
    return cli.json("zone", "add", code, "--name", "North", "--kind", "trail", actor=actor)


def _refused(result: tuple[int, object, str]) -> str:
    code, _, err = result
    assert code == 2
    return str(json.loads(err)["error"])


def _restore_without_secret_refused(
    cli: Cli, monkeypatch: pytest.MonkeyPatch, backup_path: Path
) -> None:
    """Restore with no secret in the environment is refused, exit 2."""
    monkeypatch.delenv("RIDGEWARD_ACTOR_SECRET")
    assert cli.error("restore", str(backup_path), "--force", exit_code=2) == (
        "authentication_required"
    )


def test_mutations_refused_before_bootstrap(fresh: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RIDGEWARD_ACTOR_SECRET", raising=False)
    assert _refused(_zone_add(fresh)) == "authentication_required"
    # Reads stay open in bootstrap mode.
    payload = answer(fresh, 0, "zone", "list")
    assert payload == []
    whoami = fresh.ok("auth", "whoami")
    assert whoami == {
        "authenticated": False,
        "bootstrap_open": True,
        "actor": None,
        "role": None,
    }


def test_bootstrap_creates_first_admin_only(fresh: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", "a-long-enough-secret")
    created = fresh.ok("auth", "bootstrap")
    assert created["actor"] == "dispatch"
    assert created["role"] == "admin"
    assert created["enabled"] is True
    # Bootstrap closes behind the first admin.
    assert _refused(fresh.json("auth", "bootstrap")) == "bootstrap_closed"
    # The authenticated admin can mutate.
    code, payload, _ = _zone_add(fresh)
    assert code == 0
    assert payload["code"] == "T-01"
    whoami = fresh.ok("auth", "whoami")
    assert whoami["authenticated"] is True
    assert whoami["role"] == "admin"


def test_bootstrap_requires_long_secret(fresh: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", "short")
    assert _refused(fresh.json("auth", "bootstrap")) == "secret_too_short"
    monkeypatch.delenv("RIDGEWARD_ACTOR_SECRET")
    assert _refused(fresh.json("auth", "bootstrap")) == "authentication_required"


def test_wrong_or_missing_secret_refused(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", "not-the-dispatch-secret")
    assert _refused(_zone_add(cli)) == "authentication_failed"
    monkeypatch.delenv("RIDGEWARD_ACTOR_SECRET")
    assert _refused(_zone_add(cli)) == "authentication_required"
    # Unknown actor with any secret is refused the same way.
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", TEST_SECRET)
    assert _refused(_zone_add(cli, "T-02", actor="mallory")) == "authentication_failed"


def test_viewer_cannot_mutate_operator_cannot_manage(
    cli: Cli, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET_NEW", "viewer-secret-0123456")
    cli.ok("auth", "add", "watcher", "--role", "viewer")
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET_NEW", "operator-secret-01234")
    cli.ok("auth", "add", "patroller", "--role", "operator")
    # Viewer authenticates but may not mutate.
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", "viewer-secret-0123456")
    assert _refused(_zone_add(cli, actor="watcher")) == "authorization_denied"
    assert cli.ok("auth", "whoami", actor="watcher")["role"] == "viewer"
    # Operator mutates but cannot manage credentials.
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", "operator-secret-01234")
    code, payload, _ = _zone_add(cli, actor="patroller")
    assert code == 0
    assert payload["code"] == "T-01"
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET_NEW", "another-secret-012345")
    assert (
        _refused(cli.json("auth", "add", "extra", "--role", "viewer", actor="patroller"))
        == "authorization_denied"
    )


def test_disable_enable_and_last_admin(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET_NEW", "second-admin-secret-01")
    cli.ok("auth", "add", "deputy", "--role", "admin")
    cli.ok("auth", "disable", "deputy")
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", "second-admin-secret-01")
    assert _refused(_zone_add(cli, actor="deputy")) == "authentication_failed"
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", TEST_SECRET)
    cli.ok("auth", "enable", "deputy")
    listing = cli.ok("auth", "list")
    assert [row["actor"] for row in listing] == ["deputy", "dispatch"]
    assert all("secret" not in row and "hash" not in row for row in listing)
    # Disabling the last enabled admin is refused.
    cli.ok("auth", "disable", "deputy")
    assert cli.error("auth", "disable", "dispatch") == "last_admin"


def test_rotate_secret(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET_NEW", "rotated-dispatch-secret")
    cli.ok("auth", "rotate", "dispatch")
    # The old secret stops working at once.
    assert _refused(_zone_add(cli)) == "authentication_failed"
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", "rotated-dispatch-secret")
    code, payload, _ = _zone_add(cli)
    assert code == 0
    assert payload["code"] == "T-01"


def test_secret_never_an_argument() -> None:
    # There is no --secret flag anywhere in the parser: the only
    # secret channels are the environment and a TTY prompt.
    from ridgeward.cli import build_parser

    parser = build_parser()
    help_text = parser.format_help()
    assert "--secret" not in help_text
    for action in parser._actions:
        assert "--secret" not in action.option_strings


def test_audit_trail_carries_no_secret(cli: Cli) -> None:
    cli.ok("zone", "add", "T-01", "--name", "North", "--kind", "trail")
    audit = cli.ok("audit", "list")
    rendered = json.dumps(audit)
    assert TEST_SECRET not in rendered
    actors = {row["actor"] for row in audit}
    assert actors == {"dispatch"}


def test_restore_requires_backup_admin(
    cli: Cli, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup_path = tmp_path / "backup.db"
    cli.ok("backup", str(backup_path))
    _restore_without_secret_refused(cli, monkeypatch, backup_path)
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", TEST_SECRET)
    restored = cli.ok("restore", str(backup_path), "--force")
    assert restored["schema_version"] == 44


def test_in_process_store_writes_fail_closed(tmp_path: Path) -> None:
    store = Store(tmp_path / "direct.db").open(create=True)
    try:
        # No principal, no bootstrap: domain writes are refused even
        # for in-process callers.
        with pytest.raises(RidgewardError) as refused:
            zones.create_zone(store, "dispatch", code="T-01", name="North", kind="trail")
        assert refused.value.code == "authentication_required"
        # Bootstrap arms the admin principal; writes then succeed.
        auth.bootstrap(store, "dispatch", TEST_SECRET)
        created = zones.create_zone(store, "dispatch", code="T-01", name="North", kind="trail")
        assert created["code"] == "T-01"
        # A mismatched audit actor is refused too.
        with pytest.raises(RidgewardError) as mismatched:
            zones.create_zone(store, "mallory", code="T-02", name="South", kind="trail")
        assert mismatched.value.code == "authorization_denied"
    finally:
        store.close()


def test_restore_preauth_backup_over_credentialled_db(
    cli: Cli, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    backup_path = tmp_path / "preauth.db"
    cli.ok("backup", str(backup_path))
    conn = sqlite3.connect(backup_path)
    conn.execute("DELETE FROM actor_credentials")
    conn.commit()
    conn.close()
    # --force alone cannot wipe credentials and reopen bootstrap.
    _restore_without_secret_refused(cli, monkeypatch, backup_path)
    # The live database's admin may restore it.
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", TEST_SECRET)
    restored = cli.ok("restore", str(backup_path), "--force")
    assert restored["schema_version"] == 44


def test_reads_are_open_local_trust_model(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the documented boundary: reads need no credential.

    SECURITY.md states the local-trust model explicitly; if reads ever
    become authenticated, this test and that document change together.
    """
    monkeypatch.delenv("RIDGEWARD_ACTOR_SECRET", raising=False)
    monkeypatch.delenv("RIDGEWARD_ACTOR", raising=False)
    assert "open_incidents" in cli.ok("dashboard")
    assert cli.ok("auth", "whoami")["authenticated"] is False
    # Export is a read under the same boundary: it copies records
    # out, so SECURITY.md names it beside the other reads.
    code, out, _ = cli.run("export", "members")
    assert code == 0
    assert '"kind": "members"' in out


def test_verified_cache_is_bounded() -> None:
    """The process verified-principal cache clears at its limit."""
    auth_secrets._VERIFIED.clear()
    try:
        for index in range(auth_secrets.VERIFIED_CACHE_LIMIT + 5):
            auth_secrets.remember_verified(("db", f"actor-{index}", b"x" * 32, "t"))
        assert len(auth_secrets._VERIFIED) == 5
    finally:
        auth_secrets._VERIFIED.clear()
