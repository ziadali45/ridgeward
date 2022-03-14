# Changelog

All notable changes to Ridgeward are recorded here. The format follows
Keep a Changelog, and versions follow semantic versioning.

## [Unreleased]

## [0.2.1] - 2026-12-24

### Changed

- Schema migrations split by era (`migrations_core`, `migrations_ops`)
  so no module exceeds the size cap; migration SQL is byte-identical.

## [0.2.0] - 2026-12-24

### Added

- Response teams with certification-checked rosters, dispatch
  assignments (one open dispatch per team), and mutual-aid requests,
  all feeding the incident timeline.
- Patients with triage, age bands, and a declared-count guard;
  assessments with range-checked vitals, treatments, and handovers.
- Avalanche control paths and missions (level-2 lead, recorded result)
  and a materials stock ledger with strict quantity arithmetic and
  low-stock reporting.
- Lift evacuation plans and events with per-chair evacuee accounting;
  completion requires every chair accounted for.
- Search operations with probability/coverage areas, team assignment,
  clue log, and probability-weighted coverage summary.
- Training courses, sessions with capacity, attendance, competency
  sign-offs, and derived certification eligibility.
- Availability blocks that block shift assignment, pay rates, and
  payroll summaries in exact USD cents with weekly overtime.
- Structured JSON logging (`--log-level`), `health` and `metrics`
  commands (including Prometheus format), Dockerfile, `.env.example`.
- Locked dependencies (`uv.lock`); CI installs from the lockfile and
  runs a dependency audit. Python floor is now 3.11.
- Export/import for teams and courses; wider dashboard.

### Changed

- CLI parser and handlers split by operational area; shared record
  mechanics (fetch-by-code, duplicate refusal, transitions) in one
  module.

## [0.1.0] - 2026-12-24

### Added

- Patrol members with roles, statuses, and certifications, including
  overlap refusal and renewal handling.
- Zones for trails, lifts, bowls, roads, buildings, and terrain parks,
  with difficulty and open/hold/closed status.
- Shifts and assignments enforcing active membership, role
  certification requirements valid on the shift date, and
  overlapping-shift conflict detection.
- Incidents with a reported/dispatched/on_scene/transporting/resolved
  state machine, lead assignment, timeline notes, and patient counts.
- Equipment cache with per-kind check intervals; failed checks take
  items out of service.
- Weather, snowpack, and avalanche observations with danger levels.
- Trail closures that drive zone status, with overlap refusal.
- Reports: coverage gaps, expiring and expired certifications, incident
  statistics, equipment due, member workload, zone status, dashboard.
- JSON and CSV import/export with per-row validation and partial-import
  reporting; unknown fields are refused.
- Database backup and validated restore; database and backups are
  created with 0600 permissions.
- Audit trail on every mutation with a required actor.
- Text and JSON output with a documented 0/1/2 exit-code contract.
