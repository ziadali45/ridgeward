# Architecture

Ridgeward is a single-process Python CLI over one SQLite database. The
layering is strict, and dependencies only point downward:

```
cli.py + parser_*.py     parse arguments by operational area
handlers_*.py            map arguments to domain calls, render
        |
domain modules           members, zones, shifts, incidents, equipment,
                         conditions, teams, dispatch, mutual, patients,
                         care, avalanche, materials, evacplans, liftevac,
                         searchops, searchareas, searchclues, training,
                         competency, roster, reports, transfer, exports,
                         parking, retail, tour, kids, spa, fleet, lodge,
                         banquet, loyalty registers and reports,
                         commerce cross-area reports (read-only),
                         command, heli, permits, trailheads, backup,
                         observability, records (shared record mechanics)
        |
store.py / migrations.py SQLite connection, transactions, schema
        |
errors, validation,      typed errors, input rules, vocabularies,
vocab, timeutil, config  time parsing, settings
```

## Rules the layers keep

- **Thin CLI.** `cli.py` assembles the argparse tree from the
  `parser_*` modules and vocabularies in `vocab.py`; `handlers_*`
  modules map arguments, enforce the actor requirement, call one domain
  function, and choose the exit code. `render.py` formats only; every
  derivation happens in the domain layer.
- **One home for record mechanics.** Fetch-by-code, duplicate-code
  refusal, state-transition checks, and row mapping live in
  `records.py`; domain modules keep their literal SQL and rules.
- **Observability and error tracking.** Structured JSON logs on
  stderr (`--log-level`), `health` checks with evidence, and
  `metrics` in text, JSON, or Prometheus format. Logs carry event
  names and small fields only, never database contents. Error
  tracking is local and complete: every typed refusal and every
  unexpected failure is journalled in `error_events` with its stable
  code, exit code, full leaf command (for example `member show`),
  actor, and a bounded message, on a best-effort basis that never
  masks the original error. `errors list` filters by code, command,
  actor, exit code, and a half-open time window; `errors summary`
  counts by code, command, and actor with internal errors broken
  out and each group's first/last sighting and active days stated;
  `errors trend` gives the zero-filled daily series with its
  days-with-errors count; `errors prune` is the audited
  retention path. The morning briefing, `export errors`, the
  `error_events_24h`/`internal_errors_7d` metrics gauges, and the
  `error_tracking` block in `health` all read the same journal, so
  no operational data leaves the database file for a third-party
  tracker.
- **Domain owns the rules.** Certification requirements, overlap
  conflicts, the incident state machine, closure/zone status coupling,
  and equipment check intervals are enforced in the domain modules, so
  import paths and future interfaces inherit them.
- **One transaction per multi-row write.** `Store.write_transaction`
  issues `BEGIN IMMEDIATE`; nested calls join the outer transaction.
  Check-then-write rules re-read inside the lock. Imports use a
  savepoint per row inside one transaction.
- **Append-only migrations.** `migrations.py` lists numbered schema
  steps; the store checks contiguity and applies each step atomically
  with its version bump. A database newer than the tool is refused.
- **Bound parameters everywhere.** SQL values are always parameters;
  optional filters are nullable bound parameters; LIKE search text is
  escaped.
- **Aggregations in SQL.** Reports use `GROUP BY`/`HAVING` and date
  arithmetic in SQLite rather than loading tables into Python.
- **Audit on every mutation.** Domain writes record actor, action,
  entity, and a small JSON detail in `audit_log` inside the same
  transaction as the change itself.
- **Commerce reads, areas own.** The `commerce_*` modules are a
  read-only lens over the trading areas: no tables, no writes, no
  thirteenth revenue definition. Each leaf states the area basis it
  used (sale day, closing day, check-in day, service cohort) and
  reuses the owning area's totals or lot derivation where one
  exists, so a commerce figure always traces back to an area
  report. Rates are exact basis points; yield leaves state their
  capacity denominator and require both window ends wherever days
  divide. Problem leaves answer through an `attention` count and
  exit 1, matching the area report contract.
- **No environment reads in the domain.** `config.resolve_settings`
  runs once at the CLI boundary and injects a `Settings` value.

## Data model

| Table | Holds |
|---|---|
| `members` | Patrol members: code, name, role, status, contact, joined date |
| `certifications` | Per-member certifications with issued/expiry dates |
| `zones` | Trails, lifts, bowls, roads, buildings, terrain parks |
| `shifts` | Rostered shifts per zone with minimum staffing |
| `assignments` | Member-to-shift assignments with role and status |
| `incidents` | Rescue cases with severity, mechanism, patients, lead |
| `incident_events` | Incident timeline: transitions and notes |
| `equipment` | Rescue equipment cache with check due dates |
| `equipment_checks` | Inspection history with pass/fail results |
| `observations` | Weather, snowpack, and avalanche observations |
| `closures` | Zone closures with reason and window |
| `teams` / `team_members` | Response teams and certification-checked rosters |
| `dispatch_assignments` / `mutual_aid_requests` | Team dispatch and outside help per incident |
| `patients` / `assessments` / `treatments` / `handovers` | Coded patient care records |
| `control_paths` / `control_missions` | Avalanche control paths and missions |
| `material_stock` / `material_movements` | Stock ledger with balance after each movement |
| `evacuation_plans` / `evacuation_events` / `evacuation_batches` | Lift evacuation chair accounting |
| `search_operations` / `search_areas` / `search_clues` | Search probability, coverage, clues |
| `courses` / `course_sessions` / `attendance` / `competency_signoffs` | Training and eligibility |
| `availability_blocks` / `pay_rates` | Roster blocks and hourly rates |
| `forecast_regions` / `forecast_bulletins` / `forecast_ratings` / `forecast_problems` / `forecast_evidence` | Avalanche forecast publication workflow |
| `coverage_requirements` / `schedule_availability` / `rest_rules` / `schedule_plans` / `plan_assignments` | Scheduling inputs, rest rules, planner output |
| `assets` / `purchase_orders` / `purchase_order_lines` / `recall_notices` / `recall_assets` / `warranty_claims` | Equipment lifecycle and depreciation |
| `error_events` | Local error-tracking journal: code, exit code, leaf command, actor, message |
| `boundary_segments` / `boundary_checks` / `boundary_repairs` | Ski-area boundary register, checks, repair tasks |
| `terrain_features` / `feature_inspections` / `feature_closures` | Terrain-park features and inspection cadence |
| `debriefs` / `debrief_attendees` / `debrief_lessons` / `debrief_actions` / `debrief_action_reviews` | Post-incident review and follow-up tracking |
| `wellness_checkins` / `exposure_logs` / `stand_downs` | Fatigue management and lead-ordered rest |
| `audit_log` | Every mutation: actor, action, entity, detail |
| `meta` | Schema version and creation stamp |

All datetimes are stored as naive UTC text (`YYYY-MM-DDTHH:MM:SS`) and
dates as `YYYY-MM-DD`, so lexicographic order is chronological order.
