# Architecture

Ridgeward is a single-process Python CLI over one SQLite database. The
layering is strict, and dependencies only point downward:

```
cli.py / commands.py     parse arguments, map to domain calls, render
        |
domain modules           members, zones, shifts, incidents, equipment,
                         conditions, reports, transfer, backup
        |
store.py / migrations.py SQLite connection, transactions, schema
        |
errors, validation,      typed errors, input rules, vocabularies,
vocab, timeutil, config  time parsing, settings
```

## Rules the layers keep

- **Thin CLI.** `cli.py` builds the argparse tree from the vocabularies
  in `vocab.py`; `commands.py` handlers map arguments, enforce the
  actor requirement, call one domain function, and choose the exit
  code. `render.py` formats only; every derivation happens in the
  domain layer.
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
| `audit_log` | Every mutation: actor, action, entity, detail |
| `meta` | Schema version and creation stamp |

All datetimes are stored as naive UTC text (`YYYY-MM-DDTHH:MM:SS`) and
dates as `YYYY-MM-DD`, so lexicographic order is chronological order.
