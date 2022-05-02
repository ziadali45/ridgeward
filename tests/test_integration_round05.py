"""Round 05 integration: forecast/schedule/asset exports and dashboard.

The three areas merged this round meet the older surfaces here: their
records export with stable field sets, and the morning dashboard counts
their open work alongside everything else.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from conftest import Cli, flags, seed_member, seed_zone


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


def _requirement(cli: Cli, code: str, **overrides: str) -> object:
    values = {"zone": "T-01", "role": "patroller", "weekdays": "thu"}
    values.update(overrides)
    return cli.ok("schedule", "requirement-add", code, *flags(**values))


def _asset(cli: Cli, code: str, **overrides: str) -> object:
    keys = (
        "warranty_months",
        "useful_life_months",
        "salvage_cents",
        "purchase_cost_cents",
        "acquired_on",
        "model",
        "manufacturer",
        "kind",
    )
    defaults = ("24", "60", "20000", "120000", "2025-01-15", "CP-9", "CardioPeak", "aed")
    values: dict[str, str | bool | None] = dict(zip(keys, defaults, strict=True))
    values["serial_number"] = f"SN-{code}"
    values["name"] = f"Asset {code}"
    values.update(overrides)
    return cli.ok("asset", "add", code, *flags(**values))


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


def test_requirement_export_weekdays_and_date_range(cli: Cli) -> None:
    seed_zone(cli)
    _requirement(
        cli,
        "R-WEEK",
        weekdays="fri,mon,wed",
        min_count="2",
        priority="high",
        start_time="07:30",
        end_time="15:30",
        notes="Weekday cover",
    )
    cli.ok(
        "schedule",
        "requirement-add",
        "R-RANGE",
        *flags(
            zone="T-01",
            role="medic",
            starts_on="2027-02-01",
            ends_on="2027-02-14",
            priority="critical",
        ),
    )
    cli.ok("schedule", "requirement-status", "R-RANGE", "suspended")
    records = {row["code"]: row for row in cli.ok("export", "requirements")["records"]}
    week = records["R-WEEK"]
    assert week["zone_code"] == "T-01"
    assert week["role"] == "patroller"
    assert week["min_count"] == 2
    assert week["weekdays"] == "mon,wed,fri"
    assert week["starts_on"] is None
    assert week["ends_on"] is None
    assert week["start_time"] == "07:30"
    assert week["end_time"] == "15:30"
    assert week["priority"] == "high"
    assert week["status"] == "active"
    assert week["notes"] == "Weekday cover"
    ranged = records["R-RANGE"]
    assert ranged["weekdays"] == ""
    assert ranged["starts_on"] == "2027-02-01"
    assert ranged["ends_on"] == "2027-02-14"
    assert ranged["role"] == "medic"
    assert ranged["priority"] == "critical"
    assert ranged["status"] == "suspended"
    assert ranged["min_count"] == 1


def test_requirement_export_csv_quotes_weekday_list(cli: Cli) -> None:
    seed_zone(cli)
    _requirement(cli, "R-01", weekdays="mon,wed")
    code, out, err = cli.run("export", "requirements", "--format", "csv")
    assert code == 0, err
    header, row = out.strip().splitlines()
    assert header == (
        "code,zone_code,role,min_count,weekdays,starts_on,ends_on,start_time,"
        "end_time,priority,status,notes"
    )
    assert '"mon,wed"' in row
    assert row.startswith("R-01,T-01,patroller,1,")


def test_asset_export_register_inputs_and_status(cli: Cli) -> None:
    seed_zone(cli)
    cli.ok("equipment", "add", "EQ-01", "--name", "Summit AED", "--kind", "aed", "--zone", "T-01")
    _asset(cli, "A-01", equipment="EQ-01", zone="T-01", notes="Summit cache")
    _asset(
        cli,
        "A-02",
        kind="radio",
        manufacturer="Waveform",
        model="W-7",
        serial_number="SN-RADIO-7",
        acquired_on="2025-09-01",
        purchase_cost_cents="60000",
        salvage_cents="0",
        useful_life_months="36",
        method="declining_balance",
        warranty_months="12",
    )
    records = {row["code"]: row for row in cli.ok("export", "assets")["records"]}
    aed = records["A-01"]
    assert aed["name"] == "Asset A-01"
    assert aed["kind"] == "aed"
    assert aed["manufacturer"] == "CardioPeak"
    assert aed["model"] == "CP-9"
    assert aed["serial_number"] == "SN-A-01"
    assert aed["acquired_on"] == "2025-01-15"
    assert aed["purchase_cost_cents"] == 120000
    assert aed["salvage_cents"] == 20000
    assert aed["useful_life_months"] == 60
    assert aed["depreciation_method"] == "straight_line"
    assert aed["warranty_months"] == 24
    assert aed["equipment_code"] == "EQ-01"
    assert aed["zone_code"] == "T-01"
    assert aed["status"] == "in_service"
    assert aed["notes"] == "Summit cache"
    radio = records["A-02"]
    assert radio["depreciation_method"] == "declining_balance"
    assert radio["equipment_code"] is None
    assert radio["zone_code"] is None
    assert radio["salvage_cents"] == 0


def test_asset_export_csv_and_empty_refusal(cli: Cli) -> None:
    assert cli.error("export", "assets", "--format", "csv", exit_code=2) == "empty_export"
    _asset(cli, "A-01")
    code, out, err = cli.run("export", "assets", "--format", "csv")
    assert code == 0, err
    header, row = out.strip().splitlines()
    assert header == (
        "code,name,kind,manufacturer,model,serial_number,acquired_on,"
        "purchase_cost_cents,salvage_cents,useful_life_months,depreciation_method,"
        "warranty_months,equipment_code,zone_code,status,notes"
    )
    assert row.startswith("A-01,Asset A-01,aed,CardioPeak,CP-9,SN-A-01,2025-01-15,120000,")


def test_new_export_kinds_empty_json(cli: Cli) -> None:
    for kind in ("bulletins", "requirements", "assets"):
        payload = cli.ok("export", kind)
        assert payload == {"kind": kind, "records": []}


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


def test_dashboard_schedule_latest_draft_only(cli: Cli) -> None:
    seed_zone(cli)
    _requirement(cli, "R-01", min_count="2", priority="high")
    # No patrollers exist, so both seats of the first draft stay empty.
    code, first, err = cli.json("schedule", "plan-generate", "P-OLD", "--starts-on", "2026-12-24")
    assert code in (0, 1), err
    assert first["unfilled"] == 2
    dashboard = cli.ok("dashboard")
    assert dashboard["schedule_latest_draft_unfilled_seats"] == 2
    assert dashboard["schedule_latest_draft_blocking_unfilled"] == 2
    # A newer draft with one seat replaces the older draft in the count.
    cli.ok("schedule", "requirement-status", "R-01", "suspended")
    _requirement(cli, "R-02", role="medic", priority="low")
    code, second, err = cli.json("schedule", "plan-generate", "P-NEW", "--starts-on", "2026-12-24")
    assert code in (0, 1), err
    assert second["unfilled"] == 1
    dashboard = cli.ok("dashboard")
    assert dashboard["schedule_latest_draft_unfilled_seats"] == 1
    assert dashboard["schedule_latest_draft_blocking_unfilled"] == 0
    # Discarding the newest draft falls back to the older draft.
    cli.ok("schedule", "plan-discard", "P-NEW")
    dashboard = cli.ok("dashboard")
    assert dashboard["schedule_latest_draft_unfilled_seats"] == 2
    assert dashboard["schedule_latest_draft_blocking_unfilled"] == 2


def test_dashboard_schedule_counts_without_draft(cli: Cli) -> None:
    dashboard = cli.ok("dashboard")
    assert dashboard["schedule_latest_draft_unfilled_seats"] == 0
    assert dashboard["schedule_latest_draft_blocking_unfilled"] == 0


def test_dashboard_asset_counts(cli: Cli) -> None:
    _asset(cli, "A-01")
    _asset(cli, "A-02", serial_number="SN-OTHER", manufacturer="Waveform", model="W-7")
    recall_code, notice, recall_err = cli.json(
        "asset",
        "recall-add",
        "RC-01",
        *flags(
            manufacturer="CardioPeak",
            model="CP-9",
            serial_prefix="SN-A",
            severity="high",
            issued_on="2025-06-01",
        ),
    )
    assert recall_code == 1, recall_err  # a quarantining recall is a negative answer
    assert notice["quarantined_count"] == 1
    dashboard = cli.ok("dashboard")
    assert dashboard["assets_quarantined"] == 1
    assert dashboard["recalls_open"] == 1
    assert dashboard["purchase_orders_overdue"] == 0


def test_dashboard_purchase_order_overdue(cli: Cli) -> None:
    today = datetime.now(UTC).date()
    overdue = (today - timedelta(days=3)).isoformat()
    upcoming = (today + timedelta(days=5)).isoformat()
    ordered = (today - timedelta(days=10)).isoformat()
    cli.ok(
        "asset",
        "order-add",
        "PO-LATE",
        *flags(vendor="Alpine Supply", ordered_on=ordered, expected_on=overdue),
    )
    cli.ok(
        "asset",
        "order-line",
        *flags(
            order="PO-LATE",
            description="Replacement AED pads",
            kind="aed",
            quantity="4",
            unit_cost_cents="2500",
        ),
    )
    cli.ok("asset", "order-advance", "PO-LATE", "sent")
    cli.ok(
        "asset",
        "order-add",
        "PO-SOON",
        *flags(vendor="Alpine Supply", ordered_on=ordered, expected_on=upcoming),
    )
    cli.ok(
        "asset",
        "order-line",
        *flags(
            order="PO-SOON",
            description="Radio batteries",
            kind="radio",
            quantity="8",
            unit_cost_cents="1200",
        ),
    )
    cli.ok("asset", "order-advance", "PO-SOON", "sent")
    # A draft past its expected date is not yet overdue: it was never sent.
    cli.ok(
        "asset",
        "order-add",
        "PO-DRAFT",
        *flags(vendor="Alpine Supply", ordered_on=ordered, expected_on=overdue),
    )
    dashboard = cli.ok("dashboard")
    assert dashboard["purchase_orders_overdue"] == 1
    assert dashboard["assets_quarantined"] == 0
    assert dashboard["recalls_open"] == 0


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
