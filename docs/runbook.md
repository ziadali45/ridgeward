# Operations runbook

## Morning briefing

```bash
export RIDGEWARD_ACTOR=dispatch
ridgeward dashboard
ridgeward report coverage --from 2026-12-25T00:00 --to 2026-12-26T00:00
ridgeward report equipment --within-days 7
ridgeward report certs --within-days 30
ridgeward observation list --kind avalanche --limit 5
ridgeward closure list --status active
```

Coverage, equipment, and certification reports exit 1 when they find
something that needs attention, so a briefing script can branch on the
exit code instead of parsing text. Add `--json` for machine-readable
output.

## Rostering a shift

1. Create the shift with its minimum staffing.
2. Assign members by role. Assignment refuses inactive members, members
   whose required certifications are not valid on the shift date, and
   members already rostered on an overlapping shift.
3. Re-run `report coverage` for the window; it lists each short shift
   with its shortfall until the roster is full.

## Running an incident

1. `incident report` as soon as the call comes in, with severity, zone,
   mechanism, and patient count.
2. `incident lead` to name the lead, then `incident advance CODE
   dispatched`. Dispatch without a lead is refused.
3. Advance through `on_scene` and `transporting` as the rescue
   progresses; use `incident note` for timeline detail.
4. `incident advance CODE resolved` closes the case and stamps the
   resolution time used by `report incidents`.

## Closing terrain

`closure add --zone T-01 --reason avalanche_risk` closes the zone and
records why. Overlapping active closures on one zone are refused, so
lift the current closure (`closure lift ID`) before recording a new
reason. Lifting the last active closure reopens the zone.

## Backup and restore

```bash
ridgeward backup /path/to/ridgeward-2026-12-25.db
ridgeward restore /path/to/ridgeward-2026-12-25.db --force
```

Backups use SQLite's online backup, so they are consistent even while
the database is in use, and land with 0600 permissions. Restore
validates integrity and schema version before replacing anything and
refuses to overwrite the live database without `--force`. Keep backups
off the patrol-room machine; the database holds member contact details
and incident records.

## Moving data between stations

`export members` / `export zones` / `export equipment` produce JSON
(or CSV with `--format csv`) that `import` accepts on another station.
Imports validate every row, land the valid rows, and report the failed
rows with reasons; a partial import exits 1.

## Dispatch, care, and mutual aid

Build teams before the season (`team add`, `team member-add` — roles are
certification-checked). On a call, `dispatch assign` sends one team; a
team cannot hold two open dispatches or go off duty mid-dispatch.
Advance the dispatch as the crew moves; `dispatch summary` shows open
work and average response time. Request outside help with
`mutual-aid request` and advance it as agencies respond.

Patients are coded records: `patient add` (the incident's declared
patient count is a hard cap), `assessment add` with vitals (out-of-range
values are refused, never clamped), `treatment add`, and
`handover add` to close the episode.

## Avalanche control, lift evacuation, search

Plan missions with `avalanche mission-add` (the lead must hold
`avalanche_level_2`); completing requires `--result`. Materials move
only through `avalanche material-move`; `used` movements name their
mission, and `avalanche summary` exits 1 when stock is low.

For a stopped lift, `lift start` on the lift's plan, then `lift batch`
per chair as evacuees are lowered. `lift advance CODE completed` is
refused until every chair is accounted for.

For a lost person, `search op-add`, divide the ground into areas with
probabilities totalling at most 100%, assign teams, log clues, and
watch `search summary`: coverage is weighted by probability, so
clearing unlikely ground does not inflate progress.

## Training, availability, payroll

Record courses, sessions, and attendance; a passing `training signoff`
plus recent attendance makes a member appear in `training eligibility`.
Members record `availability add` blocks for time off; shift assignment
refuses to roster over a block. `payroll report` gives gross cents per
member with weekly overtime; it exits 1 when someone worked without a
rate on file.

## Health checks

`ridgeward health` exits 1 when integrity, foreign keys, or schema
version are wrong. Scrape `ridgeward metrics --format prometheus` for
table counts and open-work gauges. Raise `--log-level info` for
structured per-command JSON logs on stderr.


## Morning briefing

Start the duty day with the composed attention list:

```bash
ridgeward report briefing
ridgeward terrain sweep
ridgeward wellness flags
ridgeward debrief actions --overdue-only
```

`report briefing` exits 1 whenever anything needs attention: overdue
boundary checks, feature inspections, and repairs; overdue or
unheld debrief work; fatigue flags; rostered members without a
check-in; active stand-downs; full parking lots and open lot
incidents; low retail stock and overdue purchase orders; tour
departures on weather hold or live bookings without a signed
waiver; kids rooms breaching their carer ratio and incidents
whose parents are not yet notified; open spa pools without an
in-range water check today and bookings still unconfirmed; and
fleet service past its meter interval with critical work orders
standing open; overdue lodge housekeeping, rooms out of
service, and no-shows; overdue banquet milestones, enquiries
without a coordinator, and spaces in maintenance; and loyalty
points expiring inside 30 days or held by suspended and closed
members. A quiet briefing (exit 0) means none of those
queues has work. Follow up in the owning area command
(`terrain`, `debrief`, `wellness`, `parking`, `retail`, `tour`,
`kids`, `spa`, `fleet`, `lodge`, `banquet`, `loyalty`) rather
than editing data by hand. The
dashboard carries the matching counts (`lots_full`,
`vehicles_inside`, `shops_open`, `low_stock_products`,
`tour_departures_today`, `kids_enrolled_today`,
`spa_bookings_today`, `fleet_service_overdue`,
`lodge_housekeeping_overdue`, `banquet_milestones_overdue`,
`loyalty_points_outstanding`, and their
neighbours), and `metrics` gauges open parking incidents,
low-stock products, today's weather holds, unnotified kids
incidents, unchecked open pools, open fleet work orders, and
overdue fleet service for alerting.

## Error tracking

Every typed refusal and every unexpected failure is journalled
locally with its stable code, exit code, full leaf command, and
actor. Internal errors are recorded by exception type only; the
exception text, which may carry record contents, is never stored
or rendered.

```bash
ridgeward errors summary --days 7
ridgeward errors trend --days 14
ridgeward errors list --code member_not_found
ridgeward errors list --command "member show" --actor dispatch
ridgeward errors list --exit-code 2
ridgeward errors list --since 2026-12-24T00:00 --until 2026-12-25T00:00
ridgeward errors prune --older-than-days 90
```

Triage order: check `internal_errors` in the summary first (those
are bugs, not operator error), then the trend for a spike day, then
`by_code`/`by_actor` for the recurring refusal -- `active_days`
separates one bad afternoon from a code that returns every
morning, and `--since`/`--until` isolates the window in question. A rising count for
one code usually means a stale script, a roster rule that no longer
matches practice, or training material that needs updating. Alert
on the Prometheus gauges `ridgeward_internal_errors_7d` (any value
above zero) and `ridgeward_error_events_24h` (against your normal
refusal rate); `ridgeward health` carries the same evidence under
`error_tracking` without changing its database-usability status.
Pruning is audited; nothing leaves the database file.
