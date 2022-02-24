# Changelog

All notable changes to Ridgeward are recorded here. The format follows
Keep a Changelog, and versions follow semantic versioning.

## [Unreleased]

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
