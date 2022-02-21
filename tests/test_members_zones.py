"""Members, certifications, and zones through the CLI."""

from __future__ import annotations

import json

from conftest import Cli, seed_member, seed_zone


def test_member_round_trip(cli: Cli) -> None:
    created = cli.ok(
        "member",
        "add",
        "m-01",
        "--name",
        "Ana Ruiz",
        "--role",
        "lead",
        "--email",
        "ana@example.org",
        "--joined-on",
        "2024-11-01",
    )
    assert created["code"] == "M-01"  # codes normalize to upper case
    assert created["name"] == "Ana Ruiz"
    assert created["status"] == "active"
    assert created["joined_on"] == "2024-11-01"

    shown = cli.ok("member", "show", "M-01")
    assert shown["email"] == "ana@example.org"
    assert shown["certifications"] == []

    updated = cli.ok("member", "update", "M-01", "--status", "leave", "--phone", "555-0100")
    assert updated["status"] == "leave"
    assert updated["phone"] == "555-0100"
    assert updated["name"] == "Ana Ruiz"


def test_member_duplicate_code_refused(cli: Cli) -> None:
    seed_member(cli, certs=())
    code, _, err = cli.json("member", "add", "M-01", "--name", "Other", "--role", "patroller")
    assert code == 1
    assert json.loads(err)["error"] == "duplicate_member_code"


def test_member_validation_errors_exit_2(cli: Cli) -> None:
    code, _, err = cli.json(
        "member",
        "add",
        "M-02",
        "--name",
        "Bad Email",
        "--role",
        "medic",
        "--email",
        "not-an-email",
    )
    assert code == 2
    assert json.loads(err)["error"] == "invalid_email"

    code, _, err = cli.json("member", "add", "x", "--name", "Short Code", "--role", "medic")
    assert code == 2
    assert json.loads(err)["error"] == "invalid_code"

    code, _, err = cli.json(
        "member",
        "add",
        "M-03",
        "--name",
        "Future",
        "--role",
        "medic",
        "--joined-on",
        "2999-01-01",
    )
    assert code == 2
    assert json.loads(err)["error"] == "date_in_future"


def test_member_not_found_exit_1(cli: Cli) -> None:
    code, _, err = cli.json("member", "show", "M-99")
    assert code == 1
    assert json.loads(err)["error"] == "member_not_found"


def test_member_update_without_fields_refused(cli: Cli) -> None:
    seed_member(cli, certs=())
    code, _, err = cli.json("member", "update", "M-01")
    assert code == 2
    assert json.loads(err)["error"] == "no_changes"


def test_member_list_filters_and_search(cli: Cli) -> None:
    seed_member(cli, "M-01", role="lead", certs=())
    seed_member(cli, "M-02", role="medic", certs=())
    cli.ok("member", "update", "M-02", "--status", "inactive")

    active = cli.ok("member", "list", "--status", "active")
    assert [row["code"] for row in active] == ["M-01"]
    medics = cli.ok("member", "list", "--role", "medic")
    assert [row["code"] for row in medics] == ["M-02"]
    # LIKE wildcards in search text match literally, not as patterns.
    assert cli.ok("member", "list", "--search", "%") == []
    found = cli.ok("member", "list", "--search", "member m-02")
    assert [row["code"] for row in found] == ["M-02"]  # LIKE is ASCII case-insensitive
    assert [row["code"] for row in found] == ["M-02"]


def test_certification_window_and_overlap(cli: Cli) -> None:
    seed_member(cli, certs=())
    code, _, err = cli.json(
        "cert",
        "add",
        "--member",
        "M-01",
        "--kind",
        "patrol",
        "--issued-on",
        "2026-01-01",
        "--expires-on",
        "2026-01-01",
    )
    assert code == 2
    assert json.loads(err)["error"] == "certification_window_invalid"

    cert = cli.ok(
        "cert",
        "add",
        "--member",
        "M-01",
        "--kind",
        "patrol",
        "--issued-on",
        "2025-01-01",
        "--expires-on",
        "2027-01-01",
        "--issuer",
        "National Patrol",
        "--cert-number",
        "NP-100",
    )
    assert cert["cert_number"] == "NP-100"

    code, _, err = cli.json(
        "cert",
        "add",
        "--member",
        "M-01",
        "--kind",
        "patrol",
        "--issued-on",
        "2026-06-01",
        "--expires-on",
        "2028-06-01",
    )
    assert code == 1
    assert json.loads(err)["error"] == "duplicate_certification"

    # A renewal starting after the old cert expires is fine.
    renewed = cli.ok(
        "cert",
        "add",
        "--member",
        "M-01",
        "--kind",
        "patrol",
        "--issued-on",
        "2027-01-02",
        "--expires-on",
        "2029-01-02",
    )
    assert renewed["issued_on"] == "2027-01-02"
    listed = cli.ok("cert", "list", "--member", "M-01")
    assert [row["expires_on"] for row in listed] == ["2027-01-01", "2029-01-02"]


def test_zone_round_trip_and_status(cli: Cli) -> None:
    zone = cli.ok(
        "zone",
        "add",
        "T-01",
        "--name",
        "North Ridge",
        "--kind",
        "trail",
        "--difficulty",
        "black",
        "--elevation-m",
        "2840",
    )
    assert zone["elevation_m"] == 2840
    assert zone["status"] == "open"

    held = cli.ok("zone", "status", "T-01", "hold")
    assert held["status"] == "hold"

    code, _, err = cli.json("zone", "status", "T-01", "hold")
    assert code == 2
    assert json.loads(err)["error"] == "no_changes"

    seed_zone(cli, "L-01", kind="lift")
    lifts = cli.ok("zone", "list", "--kind", "lift")
    assert [row["code"] for row in lifts] == ["L-01"]
    summary = cli.ok("report", "zones")
    assert summary == [{"n": 1, "status": "hold"}, {"n": 1, "status": "open"}]


def test_zone_elevation_bounds(cli: Cli) -> None:
    code, _, err = cli.json(
        "zone",
        "add",
        "T-09",
        "--name",
        "Too High",
        "--kind",
        "bowl",
        "--elevation-m",
        "12000",
    )
    assert code == 2
    assert json.loads(err)["error"] == "out_of_range"
