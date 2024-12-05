"""Radio discipline: channels, traffic rules, checks, and summaries."""

from conftest import Cli, answer, flag_values, flags, seed_member, seed_open_incident


def _message_flags(message: str, **extra: str) -> tuple[str, ...]:
    """One Summit-to-Base radio log entry on CH-01."""
    return flags(channel="CH-01", from_call="Summit", to_call="Base", message=message, **extra)


def seed_incident(cli: Cli, code: str = "INC-01") -> None:
    cli.ok(
        "incident",
        "report",
        code,
        *flags(title="Skier fall", severity="serious", zone="T-01", reported_at="2026-01-10T10:00"),
    )


def _channel(cli: Cli, code: str = "CH-01", **overrides: str) -> object:
    values = flag_values(overrides, name=f"Channel {code}", frequency="146.520")
    return cli.ok("radio", "channel-add", code, *flags(**values))


def _message(cli: Cli, exit_code: int = 0, **overrides: str) -> object:
    values = flag_values(
        overrides,
        channel="CH-01",
        from_call="Summit",
        to_call="Base",
        message="All clear on the ridge",
        at="2026-01-10T09:00:00",
    )
    return answer(cli, exit_code, "radio", "log-add", *flags(**values))


def _message_refusal(cli: Cli, exit_code: int = 2, **overrides: str) -> str:
    values = flag_values(
        overrides,
        channel="CH-01",
        from_call="Summit",
        to_call="Base",
        message="Refused traffic",
        at="2026-01-10T09:00:00",
    )
    return cli.error("radio", "log-add", *flags(**values), exit_code=exit_code)


def test_radio_channel_frequency_and_restricted_traffic(cli: Cli) -> None:
    cli.ok(
        "radio",
        "channel-add",
        "CH-01",
        *flags(name="Patrol main", frequency="146.520", purpose="patrol"),
    )
    assert (
        cli.error("radio", "channel-add", "CH-02", "--name", "Copy", "--frequency", "146.520")
        == "duplicate_frequency"
    )
    assert (
        cli.validation_error(
            "radio", "channel-add", "CH-02", "--name", "Bad", "--frequency", "channel nine"
        )
        == "invalid_frequency"
    )
    cli.ok("radio", "channel-status", "CH-01", "restricted")
    assert (
        cli.error(
            "radio",
            "log-add",
            *_message_flags("Routine check"),
        )
        == "channel_restricted"
    )
    assert (
        cli.validation_error("radio", "log-add", *_message_flags("Mayday", kind="emergency"))
        == "incident_required"
    )


def test_emergency_traffic_and_radio_checks(zone_member_cli: Cli) -> None:
    seed_incident(zone_member_cli)
    zone_member_cli.ok(
        "radio", "channel-add", "CH-01", "--name", "Patrol main", "--frequency", "146.520"
    )
    code, entry, _ = zone_member_cli.json(
        "radio",
        "log-add",
        *_message_flags(
            "Toboggan needed", kind="emergency", incident="INC-01", at="2026-01-10T10:05"
        ),
    )
    assert code == 1
    assert isinstance(entry, dict) and entry["incident_code"] == "INC-01"
    entries = zone_member_cli.ok("radio", "log-list", "--incident", "INC-01")
    assert isinstance(entries, list) and len(entries) == 1
    code, check, _ = zone_member_cli.json(
        "radio",
        "check-add",
        *flags(
            channel="CH-01",
            member="M-01",
            result="unreachable",
            location="North Ridge",
            at="2026-01-10T10:10",
        ),
    )
    assert code == 1
    assert isinstance(check, dict) and check["result"] == "unreachable"
    summary = answer(zone_member_cli, 1, "radio", "summary")
    assert isinstance(summary, dict)
    assert summary["traffic_by_kind"] == {"emergency": 1}
    assert summary["unreachable_members"][0]["member_code"] == "M-01"


def test_channel_status_filters_and_no_changes(cli: Cli) -> None:
    _channel(cli, "CH-01")
    _channel(cli, "CH-02", frequency="147.100", purpose="emergency", status="restricted")
    _channel(cli, "CH-03", frequency="148.250", purpose="lift")
    assert cli.validation_error("radio", "channel-status", "CH-01", "active") == "no_changes"
    restricted = cli.ok("radio", "channel-list", "--status", "restricted")
    assert [row["code"] for row in restricted] == ["CH-02"]
    lift = cli.ok("radio", "channel-list", "--purpose", "lift")
    assert [row["code"] for row in lift] == ["CH-03"]
    assert lift[0]["frequency"] == "148.250"
    patrol_active = cli.ok("radio", "channel-list", "--status", "active", "--purpose", "patrol")
    assert [row["code"] for row in patrol_active] == ["CH-01"]
    retired = cli.ok("radio", "channel-status", "CH-03", "retired")
    assert retired["status"] == "retired"


def test_retired_and_restricted_channel_traffic(zone_cli: Cli) -> None:
    seed_open_incident(zone_cli)
    _channel(zone_cli, "CH-01", status="restricted", purpose="emergency")
    _channel(zone_cli, "CH-02", frequency="147.100")
    zone_cli.ok("radio", "channel-status", "CH-02", "retired")
    routine = _message_refusal(zone_cli, exit_code=1, message="Routine check")
    assert routine == "channel_restricted"
    emergency = _message(
        zone_cli, exit_code=1, kind="emergency", incident="INC-01", message="Need a toboggan"
    )
    assert emergency["kind"] == "emergency"
    assert emergency["incident_code"] == "INC-01"
    retired_log = _message_refusal(
        zone_cli, exit_code=1, channel="CH-02", message="Anyone there", at="2026-01-10T09:05:00"
    )
    assert retired_log == "channel_retired"
    seed_member(zone_cli, "M-01", certs=())
    retired_check = zone_cli.error(
        "radio",
        "check-add",
        *flags(channel="CH-02", member="M-01", result="clear", at="2026-01-10T09:10:00"),
    )
    assert retired_check == "channel_retired"


def test_radio_log_validation(cli: Cli) -> None:
    _channel(cli)
    assert _message_refusal(cli, to_call="summit") == "radio_self_call"
    assert _message_refusal(cli, at="2999-01-10T09:00:00") == "date_in_future"
    assert _message_refusal(cli, kind="medical") == "incident_required"
    assert cli.ok("radio", "log-list", "--channel", "CH-01") == []


def test_radio_log_and_check_filters(zone_cli: Cli) -> None:
    seed_member(zone_cli, "M-01", certs=())
    seed_member(zone_cli, "M-02", certs=())
    seed_open_incident(zone_cli)
    _channel(zone_cli, "CH-01")
    _channel(zone_cli, "CH-02", frequency="147.100", purpose="dispatch")
    _message(zone_cli, message="First routine")
    _message(zone_cli, channel="CH-02", message="Dispatch copy", at="2026-01-10T09:05:00")
    _message(
        zone_cli,
        exit_code=1,
        kind="emergency",
        incident="INC-01",
        message="Need help",
        at="2026-01-10T09:10:00",
    )
    by_channel = zone_cli.ok("radio", "log-list", "--channel", "CH-02")
    assert [row["message"] for row in by_channel] == ["Dispatch copy"]
    by_incident = zone_cli.ok("radio", "log-list", "--incident", "INC-01")
    assert [row["message"] for row in by_incident] == ["Need help"]
    by_kind = zone_cli.ok("radio", "log-list", "--kind", "routine")
    assert [row["message"] for row in by_kind] == ["First routine", "Dispatch copy"]
    limited = zone_cli.ok("radio", "log-list", "--limit", "2")
    assert [row["message"] for row in limited] == ["First routine", "Dispatch copy"]
    zone_cli.ok(
        "radio",
        "check-add",
        *flags(
            channel="CH-01",
            member="M-01",
            result="clear",
            location="Summit",
            at="2026-01-10T08:00:00",
        ),
    )
    zone_cli.ok(
        "radio",
        "check-add",
        *flags(
            channel="CH-01",
            member="M-02",
            result="weak",
            location="Cirque",
            at="2026-01-10T08:30:00",
        ),
    )
    mine = zone_cli.ok("radio", "check-list", "--member", "M-01")
    assert len(mine) == 1
    assert mine[0]["result"] == "clear"
    assert mine[0]["location"] == "Summit"
    weak = zone_cli.ok("radio", "check-list", "--result", "weak")
    assert [row["member_code"] for row in weak] == ["M-02"]
    future_check = zone_cli.validation_error(
        "radio",
        "check-add",
        *flags(channel="CH-01", member="M-01", result="clear", at="2999-01-10T08:00:00"),
    )
    assert future_check == "date_in_future"


def test_radio_summary_stale_and_unreachable(cli: Cli) -> None:
    seed_member(cli, "M-01", certs=())
    seed_member(cli, "M-02", certs=())
    seed_member(cli, "M-03", certs=())
    _channel(cli)
    _message(cli, message="Morning traffic")
    answer(
        cli,
        1,
        "radio",
        "check-add",
        *flags(
            channel="CH-01",
            member="M-02",
            result="unreachable",
            location="North bowl",
            at="2026-01-10T08:00:00",
        ),
    )
    summary = answer(cli, 1, "radio", "summary", "--stale-hours", "12")
    assert summary["traffic_by_kind"] == {"routine": 1}
    # Nobody has a clear check inside the window, so all three are stale.
    assert summary["members_without_clear_check"] == ["M-01", "M-02", "M-03"]
    assert summary["unreachable_members"] == [
        {"member_code": "M-02", "last_unreachable_at": "2026-01-10T08:00:00"}
    ]
