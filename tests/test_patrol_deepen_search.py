"""Patrol-core deepening: search gaps report."""

from conftest import Cli, seed_member, seed_zone


def test_search_gaps_rank_remaining_probability(cli: Cli) -> None:
    seed_zone(cli, "B-01", kind="bowl")
    seed_member(cli, "M-01")
    cli.ok("team", "add", "TEAM-01", "--name", "Search Team", "--kind", "search")
    cli.ok("team", "member-add", "TEAM-01", "M-01", "--role", "searcher")
    cli.ok("search", "op-add", "SRCH-01", "--lead", "M-01", "--subject", "skier in red")
    for code, name, priority, probability in [
        ("AREA-01", "North Bowl", "1", "60"),
        ("AREA-02", "Glacier tongue", "2", "25"),
    ]:
        cli.ok(
            "search",
            "area-add",
            code,
            "--operation",
            "SRCH-01",
            "--name",
            name,
            "--priority",
            priority,
            "--probability",
            probability,
        )
    cli.ok("search", "area-assign", "AREA-01", "TEAM-01")
    cli.ok("search", "area-advance", "AREA-01", "searching", "--coverage", "50")
    cli.ok(
        "search",
        "clue-add",
        "--operation",
        "SRCH-01",
        "--kind",
        "track",
        "--description",
        "single ski track heading east",
        "--area",
        "AREA-02",
        "--significance",
        "high",
        "--found-at",
        "2026-01-10T09:00:00",
    )
    code, payload, _ = cli.json("search", "gaps", "SRCH-01")
    assert code == 1
    assert payload["probability_allocated_percent"] == 85
    assert payload["probability_unallocated_percent"] == 15
    assert payload["remaining_probability_x100"] == 3000 + 2500
    assert [row["area_code"] for row in payload["areas"]] == ["AREA-01", "AREA-02"]
    assert payload["areas"][0]["remaining_probability_x100"] == 3000
    assert payload["areas"][1]["unassigned_high_priority"] is True
    assert len(payload["unverified_high_clues"]) == 1
    assert payload["attention_count"] == 2
    assert cli.error("search", "gaps", "SRCH-99") == "search_op_not_found"


def test_search_gaps_excluded_area_holds_no_probability(cli: Cli) -> None:
    seed_member(cli, "M-01")
    cli.ok("search", "op-add", "SRCH-02", "--lead", "M-01", "--subject", "lost hiker")
    cli.ok(
        "search",
        "area-add",
        "AREA-09",
        "--operation",
        "SRCH-02",
        "--name",
        "Crevasse field",
        "--priority",
        "5",
        "--probability",
        "30",
    )
    cli.ok("search", "area-advance", "AREA-09", "excluded", "--note", "no safe access")
    payload = cli.ok("search", "gaps", "SRCH-02")
    assert payload["probability_allocated_percent"] == 0
    assert payload["probability_unallocated_percent"] == 100
    assert payload["remaining_probability_x100"] == 0
    assert payload["areas"][0]["status"] == "excluded"
    assert payload["areas"][0]["unassigned_high_priority"] is False
    assert payload["attention_count"] == 0
