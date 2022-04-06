"""Backcountry permits: capacity, party accounting, overdue detection."""

from __future__ import annotations

from conftest import Cli, seed_zone


def seed_trailhead(cli: Cli, capacity: int = 2) -> None:
    seed_zone(cli)
    cli.ok(
        "permit",
        "trailhead-add",
        "TH-01",
        "--name",
        "North trailhead",
        "--zone",
        "T-01",
        "--capacity-parties",
        str(capacity),
    )


def issue(
    cli: Cli,
    code: str,
    *,
    party_size: int = 4,
    starts: str = "2026-12-24",
    expected: str = "2026-12-24T18:00:00",
) -> dict[str, object]:
    payload = cli.ok(
        "permit",
        "issue",
        code,
        "--trailhead",
        "TH-01",
        "--leader",
        "Ana Ruiz",
        "--contact",
        "radio channel 3",
        "--party-size",
        str(party_size),
        "--route",
        "North ridge loop",
        "--starts-on",
        starts,
        "--expected-return-at",
        expected,
        "--vehicle-plate",
        "ABC-123",
    )
    assert isinstance(payload, dict)
    return payload


def test_trailhead_capacity_per_day(cli: Cli) -> None:
    seed_trailhead(cli, capacity=2)
    issue(cli, "BP-01")
    issue(cli, "BP-02")
    assert (
        cli.error(
            "permit",
            "issue",
            "BP-03",
            "--trailhead",
            "TH-01",
            "--leader",
            "Bo",
            "--contact",
            "phone",
            "--party-size",
            "2",
            "--route",
            "Loop",
            "--starts-on",
            "2026-12-24",
            "--expected-return-at",
            "2026-12-24T18:00:00",
        )
        == "trailhead_at_capacity"
    )
    # Another day has its own capacity.
    issue(cli, "BP-03", starts="2026-12-25", expected="2026-12-25T18:00:00")
    assert [t["code"] for t in cli.ok("permit", "trailhead-list")] == ["TH-01"]
    assert cli.ok("permit", "trailhead-show", "TH-01")["capacity_parties"] == 2
    # Party size cap is a validation refusal, not a clamp.
    assert (
        cli.error(
            "permit",
            "issue",
            "BP-04",
            "--trailhead",
            "TH-01",
            "--leader",
            "Cy",
            "--contact",
            "phone",
            "--party-size",
            "13",
            "--route",
            "Loop",
            "--starts-on",
            "2026-12-26",
            "--expected-return-at",
            "2026-12-26T18:00:00",
            exit_code=2,
        )
        == "out_of_range"
    )


def test_party_accounting_and_partial_returns(cli: Cli) -> None:
    seed_trailhead(cli)
    permit = issue(cli, "BP-01", party_size=4)
    assert permit["status"] == "issued"
    active = cli.ok("permit", "advance", "BP-01", "active")
    assert active["checked_in_at"] is not None
    # Closing with members missing is refused with the count.
    assert (
        cli.error("permit", "advance", "BP-01", "returned", "--members-returned", "3")
        == "party_not_accounted"
    )
    code, payload, _ = cli.json("permit", "partial-return", "BP-01", "--members-returned", "3")
    assert code == 1  # party still out: a negative answer, not success
    assert payload["members_returned"] == 3
    assert payload["status"] == "active"
    # The count cannot go backwards.
    assert (
        cli.error("permit", "partial-return", "BP-01", "--members-returned", "2", exit_code=2)
        == "returned_count_regressed"
    )
    returned = cli.ok("permit", "advance", "BP-01", "returned", "--members-returned", "4")
    assert returned["status"] == "returned"
    assert returned["returned_at"] is not None
    assert cli.ok("permit", "show", "BP-01")["members_returned"] == 4
    assert [p["code"] for p in cli.ok("permit", "list", "--status", "returned")] == ["BP-01"]


def test_overdue_detection_and_sweep(cli: Cli) -> None:
    seed_trailhead(cli)
    issue(cli, "BP-01", party_size=3, starts="2020-01-01", expected="2020-01-01T18:00:00")
    cli.ok("permit", "advance", "BP-01", "active")
    code, _, _ = cli.json("permit", "partial-return", "BP-01", "--members-returned", "1")
    assert code == 1
    code, payload, _ = cli.json("permit", "overdue")
    assert code == 1
    assert [row["code"] for row in payload] == ["BP-01"]
    code, summary, _ = cli.json("permit", "summary")
    assert code == 1
    assert summary["overdue_permits"] == ["BP-01"]
    assert summary["unaccounted_members"] == 2
    code, marked, _ = cli.json("permit", "mark-overdue")
    assert code == 1
    assert marked == {"marked_overdue": ["BP-01"], "count": 1}
    assert cli.ok("permit", "show", "BP-01")["status"] == "overdue"
    # Trailhead cannot close with a party still out.
    assert cli.error("permit", "trailhead-status", "TH-01", "closed") == ("trailhead_parties_out")
    returned = cli.ok("permit", "advance", "BP-01", "returned")
    assert returned["members_returned"] == 3
    code, payload, _ = cli.json("permit", "overdue")
    assert code == 0 and payload == []
    assert cli.ok("permit", "trailhead-status", "TH-01", "closed")["status"] == "closed"
    assert (
        cli.error(
            "permit",
            "issue",
            "BP-02",
            "--trailhead",
            "TH-01",
            "--leader",
            "Ana",
            "--contact",
            "radio",
            "--party-size",
            "2",
            "--route",
            "Loop",
            "--starts-on",
            "2026-12-24",
            "--expected-return-at",
            "2026-12-24T18:00:00",
        )
        == "trailhead_closed"
    )
