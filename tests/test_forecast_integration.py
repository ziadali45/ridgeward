"""Forecast integration: bulletin exports and dashboard danger counts.

Published bulletins export with their public record, and the morning
dashboard counts live danger alongside the rest of the open work.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from conftest import Cli, flags, seed_member


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S")


def _live_window() -> dict[str, str]:
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    return {
        "valid_from": _stamp(now - timedelta(hours=2)),
        "valid_until": _stamp(now + timedelta(hours=22)),
    }


def _region(cli: Cli, code: str, name: str) -> object:
    return cli.ok("forecast", "region-add", code, *flags(name=name))


def _bulletin(cli: Cli, code: str, region: str, headline: str) -> object:
    values = {
        "region": region,
        "author": "M-01",
        "headline": headline,
        "summary": f"Summary for {code}.",
        "no_problem": "No avalanche problem identified.",
        **_live_window(),
    }
    return cli.ok("forecast", "add", code, *flags(**values))


def _publish(cli: Cli, code: str, level: int, observed_hours_ago: int = 3) -> object:
    cli.ok(
        "forecast",
        "rating-set",
        code,
        *flags(band="alpine", level=str(level), trend="rising"),
    )
    observed = _stamp(datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=observed_hours_ago))
    cli.ok(
        "forecast",
        "evidence-add",
        code,
        *flags(kind="snowpack", summary="CT12 on buried facets", observed_at=observed),
    )
    cli.ok("forecast", "advance", code, "in_review")
    return cli.ok("forecast", "publish", code, *flags(reviewer="M-02"))


def _authors(cli: Cli) -> None:
    seed_member(cli, "M-01", certs=())
    seed_member(cli, "M-02", certs=())


def _forecast_scenario(cli: Cli) -> None:
    _authors(cli)
    _region(cli, "FR-DANGER", "Danger Bowl")
    _region(cli, "FR-CALM", "Calm Ridge")
    _region(cli, "FR-STALE", "Quiet Cirque")
    _region(cli, "FR-OFF", "Suspended Slope")
    cli.ok("forecast", "region-status", "FR-OFF", "suspended")
    _bulletin(cli, "B-DANGER", "FR-DANGER", "Wind slab on lee aspects")
    _publish(cli, "B-DANGER", 3)
    _bulletin(cli, "B-CALM", "FR-CALM", "Settled spring snowpack")
    _publish(cli, "B-CALM", 2)


def test_bulletin_export_carries_public_record(cli: Cli) -> None:
    _forecast_scenario(cli)
    payload = cli.ok("export", "bulletins")
    assert payload["kind"] == "bulletins"
    records = {row["code"]: row for row in payload["records"]}
    assert sorted(records) == ["B-CALM", "B-DANGER"]
    danger = records["B-DANGER"]
    assert danger["region_code"] == "FR-DANGER"
    assert danger["author_code"] == "M-01"
    assert danger["reviewer_code"] == "M-02"
    assert danger["status"] == "published"
    assert danger["headline"] == "Wind slab on lee aspects"
    assert danger["summary"] == "Summary for B-DANGER."
    assert danger["no_problem_statement"] == "No avalanche problem identified."
    assert danger["overall_danger"] == 3
    assert danger["danger_label"] == "considerable"
    assert danger["supersedes_code"] is None
    assert danger["superseded_by_code"] is None
    assert danger["published_at"] is not None
    assert danger["valid_from"] < danger["valid_until"]
    calm = records["B-CALM"]
    assert calm["overall_danger"] == 2
    assert calm["danger_label"] == "moderate"
    assert calm["region_code"] == "FR-CALM"


def test_bulletin_export_includes_drafts_without_danger(cli: Cli) -> None:
    seed_member(cli, "M-01", certs=())
    _region(cli, "FR-01", "North Alps")
    _bulletin(cli, "B-DRAFT", "FR-01", "Draft headline")
    records = cli.ok("export", "bulletins")["records"]
    assert len(records) == 1
    assert records[0]["status"] == "draft"
    assert records[0]["overall_danger"] is None
    assert records[0]["danger_label"] is None
    assert records[0]["reviewer_code"] is None
    assert records[0]["published_at"] is None


def test_bulletin_export_csv_header_and_empty_refusal(cli: Cli) -> None:
    assert cli.error("export", "bulletins", "--format", "csv", exit_code=2) == "empty_export"
    _forecast_scenario(cli)
    code, out, err = cli.run("export", "bulletins", "--format", "csv")
    assert code == 0, err
    lines = out.strip().splitlines()
    assert lines[0] == (
        "code,region_code,author_code,reviewer_code,valid_from,valid_until,status,"
        "headline,summary,no_problem_statement,overall_danger,danger_label,"
        "supersedes_code,superseded_by_code,published_at,notes"
    )
    assert len(lines) == 3
    assert any("B-DANGER,FR-DANGER,M-01,M-02" in line for line in lines[1:])


def test_dashboard_forecast_counts(cli: Cli) -> None:
    _forecast_scenario(cli)
    dashboard = cli.ok("dashboard")
    assert dashboard["forecast_current_regions"] == 2
    assert dashboard["forecast_danger_regions"] == 1
    # FR-STALE has no bulletin; suspended FR-OFF is exempt.
    assert dashboard["forecast_stale_regions"] == 1


def test_dashboard_forecast_counts_when_nothing_published(cli: Cli) -> None:
    _region(cli, "FR-01", "North Alps")
    dashboard = cli.ok("dashboard")
    assert dashboard["forecast_current_regions"] == 0
    assert dashboard["forecast_danger_regions"] == 0
    assert dashboard["forecast_stale_regions"] == 1


def test_dashboard_exit_code_stays_zero_with_open_work(cli: Cli) -> None:
    _forecast_scenario(cli)
    code, payload, err = cli.json("dashboard")
    assert code == 0, err
    assert payload["forecast_stale_regions"] == 1
    assert payload["forecast_danger_regions"] == 1


def test_bulletin_export_orders_newest_window_first(cli: Cli) -> None:
    _authors(cli)
    _region(cli, "FR-ORDER", "Ordering Alps")
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    windows = {
        "B-EARLY": (now - timedelta(hours=30), now - timedelta(hours=6)),
        "B-LIVE": (now - timedelta(hours=2), now + timedelta(hours=22)),
        "B-NEXT": (now + timedelta(hours=24), now + timedelta(hours=48)),
    }
    for code, (starts, ends) in windows.items():
        cli.ok(
            "forecast",
            "add",
            code,
            *flags(
                region="FR-ORDER",
                author="M-01",
                headline=f"Headline {code}",
                summary=f"Summary {code}",
                no_problem="No avalanche problem identified.",
                valid_from=_stamp(starts),
                valid_until=_stamp(ends),
            ),
        )
    _publish(cli, "B-LIVE", 5)
    cli.ok("forecast", "advance", "B-NEXT", "in_review")
    records = cli.ok("export", "bulletins")["records"]
    assert [row["code"] for row in records] == ["B-NEXT", "B-LIVE", "B-EARLY"]
    assert [row["status"] for row in records] == ["in_review", "published", "draft"]
    live = records[1]
    assert live["overall_danger"] == 5
    assert live["danger_label"] == "extreme"
    assert live["headline"] == "Headline B-LIVE"
    assert records[0]["overall_danger"] is None
    assert records[0]["published_at"] is None
    assert records[2]["reviewer_code"] is None
    dashboard = cli.ok("dashboard")
    assert dashboard["forecast_current_regions"] == 1
    assert dashboard["forecast_danger_regions"] == 1
    assert dashboard["forecast_stale_regions"] == 0
    assert dashboard["schedule_latest_draft_unfilled_seats"] == 0
    assert dashboard["recalls_open"] == 0
    assert dashboard["purchase_orders_overdue"] == 0


def test_dashboard_counts_only_live_danger(cli: Cli) -> None:
    _authors(cli)
    _region(cli, "FR-PAST", "Yesterday Bowl")
    _region(cli, "FR-FUTURE", "Tomorrow Ridge")
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    cli.ok(
        "forecast",
        "add",
        "B-PAST",
        *flags(
            region="FR-PAST",
            author="M-01",
            headline="Earlier was considerable",
            summary="Since expired by the duty officer.",
            no_problem="No avalanche problem identified.",
            valid_from=_stamp(now - timedelta(hours=2)),
            valid_until=_stamp(now + timedelta(hours=22)),
        ),
    )
    _publish(cli, "B-PAST", 4)
    cli.ok("forecast", "advance", "B-PAST", "expired")
    cli.ok(
        "forecast",
        "add",
        "B-FUTURE",
        *flags(
            region="FR-FUTURE",
            author="M-01",
            headline="Tomorrow looks high",
            summary="The window has not opened.",
            no_problem="No avalanche problem identified.",
            valid_from=_stamp(now + timedelta(hours=6)),
            valid_until=_stamp(now + timedelta(hours=30)),
        ),
    )
    _publish(cli, "B-FUTURE", 4)
    dashboard = cli.ok("dashboard")
    # Neither bulletin is live, so both regions read stale, not danger.
    assert dashboard["forecast_current_regions"] == 0
    assert dashboard["forecast_danger_regions"] == 0
    assert dashboard["forecast_stale_regions"] == 2
    records = {row["code"]: row for row in cli.ok("export", "bulletins")["records"]}
    assert records["B-PAST"]["danger_label"] == "high"
    assert records["B-FUTURE"]["overall_danger"] == 4
    assert records["B-PAST"]["status"] == "expired"
    assert records["B-FUTURE"]["status"] == "published"
