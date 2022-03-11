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
