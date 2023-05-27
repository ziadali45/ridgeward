"""Patrol-core deepening: search gaps report."""

from conftest import Cli, flags, seed_member, seed_zone


def test_search_gaps_rank_remaining_probability(cli: Cli) -> None:
    seed_zone(cli, "B-01", kind="bowl")
    seed_member(cli, "M-01")
    cli.ok("team", "add", "TEAM-01", "--name", "Search Team", "--kind", "search")
    cli.ok("team", "member-add", "TEAM-01", "M-01", "--role", "searcher")
    cli.ok("search", "op-add", "SRCH-01", "--lead", "M-01", "--subject", "skier in red")
    cli.ok(
        "search",
        "area-add",
        "AREA-01",
        *flags(operation="SRCH-01", name="North Bowl", zone="B-01", priority="1", probability="60"),
    )
    cli.ok(
        "search",
        "area-add",
        "AREA-02",
        *flags(operation="SRCH-01", name="Glacier tongue", priority="2", probability="25"),
    )
    cli.ok("search", "area-assign", "AREA-01", "TEAM-01")
    cli.ok("search", "area-advance", "AREA-01", "searching", "--coverage", "50")
    cli.ok(
        "search",
        "clue-add",
        *flags(
            operation="SRCH-01",
            kind="track",
            description="single ski track heading east",
            area="AREA-02",
            significance="high",
            found_at="2026-01-10T09:00:00",
        ),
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
