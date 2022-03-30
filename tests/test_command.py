"""Incident command: posts, roles, periods, objectives, resource orders."""

from __future__ import annotations

from conftest import Cli, seed_member, seed_zone


def seed_post(cli: Cli) -> None:
    seed_zone(cli)
    seed_member(cli, "M-01", role="lead")
    seed_member(cli, "M-02", role="patroller")
    cli.ok(
        "incident",
        "report",
        "INC-01",
        "--title",
        "Avalanche burial",
        "--severity",
        "critical",
        "--zone",
        "T-01",
        "--patient-count",
        "2",
        "--reported-at",
        "2026-12-23T06:00:00",
    )
    cli.ok(
        "command",
        "post-add",
        "CP-01",
        "--incident",
        "INC-01",
        "--name",
        "Base command",
        "--location",
        "Patrol hut",
    )


def test_one_active_post_per_incident(cli: Cli) -> None:
    seed_post(cli)
    cli.ok("command", "post-add", "CP-02", "--incident", "INC-01", "--name", "Forward post")
    assert cli.ok("command", "post-status", "CP-01", "active")["status"] == "active"
    assert cli.error("command", "post-status", "CP-02", "active") == "command_post_already_active"
    posts = cli.ok("command", "post-list", "--incident", "INC-01")
    assert [post["code"] for post in posts] == ["CP-01", "CP-02"]
    assert cli.ok("command", "post-show", "CP-01")["incident_code"] == "INC-01"
    assert cli.error("command", "post-show", "CP-99") == "command_post_not_found"


def test_command_roles_holder_rules(cli: Cli) -> None:
    seed_post(cli)
    cli.ok("command", "post-status", "CP-01", "active")
    # Commander must be a lead; a patroller is refused.
    assert (
        cli.error(
            "command",
            "role-assign",
            "--post",
            "CP-01",
            "--role",
            "incident_commander",
            "--member",
            "M-02",
        )
        == "commander_must_be_lead"
    )
    assigned = cli.ok(
        "command",
        "role-assign",
        "--post",
        "CP-01",
        "--role",
        "incident_commander",
        "--member",
        "M-01",
    )
    assert assigned["member_code"] == "M-01"
    # Held role and busy member are both refused.
    assert (
        cli.error(
            "command",
            "role-assign",
            "--post",
            "CP-01",
            "--role",
            "incident_commander",
            "--agency",
            "County rescue",
        )
        == "command_role_held"
    )
    assert (
        cli.error(
            "command",
            "role-assign",
            "--post",
            "CP-01",
            "--role",
            "operations",
            "--member",
            "M-01",
        )
        == "member_already_in_command"
    )
    # Multi-agency holder by agency name, then relieve and reassign.
    liaison = cli.ok(
        "command",
        "role-assign",
        "--post",
        "CP-01",
        "--role",
        "liaison",
        "--agency",
        "County rescue",
    )
    assert liaison["agency"] == "County rescue"
    assert liaison["member_code"] is None
    relieved = cli.ok("command", "role-relieve", "--post", "CP-01", "--role", "liaison")
    assert relieved["relieved_at"] is not None
    assert (
        cli.error("command", "role-relieve", "--post", "CP-01", "--role", "liaison")
        == "command_role_not_held"
    )
    active = cli.ok("command", "role-list", "--post", "CP-01")
    assert [role["role"] for role in active] == ["incident_commander"]
    everyone = cli.ok("command", "role-list", "--post", "CP-01", "--include-relieved")
    assert len(everyone) == 2
    assert (
        cli.error(
            "command",
            "role-assign",
            "--post",
            "CP-01",
            "--role",
            "finance",
            exit_code=2,
        )
        == "role_holder_required"
    )


def test_operational_periods_and_objectives(cli: Cli) -> None:
    seed_post(cli)
    cli.ok("command", "post-status", "CP-01", "active")
    first = cli.ok(
        "command",
        "period-add",
        "--post",
        "CP-01",
        "--starts-at",
        "2026-12-24T08:00:00",
        "--ends-at",
        "2026-12-24T20:00:00",
    )
    assert first["number"] == 1
    assert (
        cli.error(
            "command",
            "period-add",
            "--post",
            "CP-01",
            "--starts-at",
            "2026-12-24T12:00:00",
            "--ends-at",
            "2026-12-25T00:00:00",
        )
        == "period_overlap"
    )
    assert (
        cli.error(
            "command",
            "period-add",
            "--post",
            "CP-01",
            "--starts-at",
            "2026-12-25T08:00:00",
            "--ends-at",
            "2026-12-27T08:00:00",
            exit_code=2,
        )
        == "period_too_long"
    )
    second = cli.ok(
        "command",
        "period-add",
        "--post",
        "CP-01",
        "--starts-at",
        "2026-12-24T20:00:00",
        "--ends-at",
        "2026-12-25T08:00:00",
    )
    assert second["number"] == 2
    cli.ok("command", "period-status", "--post", "CP-01", "--number", "1", "active")
    assert (
        cli.error("command", "period-status", "--post", "CP-01", "--number", "2", "active")
        == "period_already_active"
    )
    objective = cli.ok(
        "command",
        "objective-add",
        "--post",
        "CP-01",
        "--period",
        "1",
        "--text",
        "Complete primary search",
        "--priority",
        "critical",
    )
    assert objective["status"] == "open"
    # Open objectives block closing; the list itself is a negative answer.
    code, payload, _ = cli.json("command", "objective-list", "--post", "CP-01", "--period", "1")
    assert code == 1
    assert payload[0]["text"] == "Complete primary search"
    assert (
        cli.error("command", "period-status", "--post", "CP-01", "--number", "1", "closed")
        == "open_objectives"
    )
    met = cli.ok("command", "objective-status", str(objective["id"]), "met")
    assert met["status"] == "met"
    assert (
        cli.error("command", "objective-status", str(objective["id"]), "dropped")
        == "objective_closed"
    )
    closed = cli.ok("command", "period-status", "--post", "CP-01", "--number", "1", "closed")
    assert closed["status"] == "closed"
    periods = cli.ok("command", "period-list", "--post", "CP-01")
    assert [period["number"] for period in periods] == [1, 2]


def test_resource_orders_block_demobilization(cli: Cli) -> None:
    seed_post(cli)
    cli.ok("command", "post-status", "CP-01", "active")
    order = cli.ok(
        "command",
        "order-add",
        "RO-01",
        "--post",
        "CP-01",
        "--kind",
        "personnel",
        "--description",
        "Probe team",
        "--quantity",
        "6",
        "--priority",
        "high",
        "--needed-by",
        "2999-01-01T08:00:00",
    )
    assert order["status"] == "requested"
    assert order["quantity"] == 6
    # Cannot skip approval, cannot demobilize with the order open.
    assert cli.error("command", "order-advance", "RO-01", "filled") == ("invalid_state_transition")
    assert cli.error("command", "post-status", "CP-01", "demobilized") == "open_resource_orders"
    code, payload, _ = cli.json("command", "summary")
    assert code == 1
    assert payload["open_orders_by_priority"] == {"high": 1}
    assert payload["posts_by_status"] == {"active": 1}
    cli.ok("command", "order-advance", "RO-01", "approved")
    cli.ok("command", "order-advance", "RO-01", "ordered")
    filled = cli.ok("command", "order-advance", "RO-01", "filled")
    assert filled["filled_at"] is not None
    assert cli.ok("command", "order-list", "--post", "CP-01")[0]["status"] == "filled"
    demobilized = cli.ok("command", "post-status", "CP-01", "demobilized")
    assert demobilized["demobilized_at"] is not None
    assert (
        cli.error(
            "command",
            "order-add",
            "RO-02",
            "--post",
            "CP-01",
            "--kind",
            "supplies",
            "--description",
            "Batteries",
        )
        == "command_post_demobilized"
    )
