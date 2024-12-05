# Ridgeward

Ridgeward is a command line tool for ski patrol and mountain rescue
operations: patrol members and certifications, zones (trails, lifts,
bowls), shift rosters with certification and conflict rules, incidents
with a rescue state machine, response-team dispatch and mutual aid,
patient triage and care records, avalanche control missions and
materials stock, lift evacuation accounting, search operations with
weighted coverage, training and competency sign-offs, availability and
payroll, equipment checks, weather and avalanche observations, trail
closures, weather-station telemetry with threshold alerts, snowpack
profiles and stability tests, trail grooming runs and plans, snowcat
fleet maintenance and fuel logs, radio channels/log/checks, incident
cost-recovery invoicing in exact USD cents, a volunteer program with
onboarding gates, safety campaigns and signage inspections,
incident command posts with operational periods and resource
orders, helicopter flight requests gated on weather minima with
hoist/short-haul legs, backcountry permits with party accounting
and overdue detection, parking and shuttle transport, retail
shops, guided tours, a kids club with ratio-gated rooms, a spa and
wellness centre with water-checked pools, a vehicle fleet workshop
with meter-based service schedules, lodge lodging with earned room
readiness, weddings and banquets with earned confirmation, a
loyalty programme with derived tiers and expiring points,
operational reports,
import/export, and
backup/restore. It stores everything in a single SQLite database file
and needs no server and no third-party runtime dependencies.

## Install

Requires Python 3.11 or newer.

```bash
pip install .
ridgeward --version
```

For development:

```bash
uv sync --locked --extra dev
uv run python -m pytest
uv run ruff check src tests scripts
uv run mypy
uv run python scripts/check_duplication.py
```

A devcontainer definition (`.devcontainer/`) and a Compose file for
running the CLI against a named data volume are included:

```bash
docker compose run ridgeward init
docker compose run ridgeward dashboard
```

## Quick start

Every mutation needs an authenticated actor. Bootstrap creates the
first admin; the secret travels only through the environment, never
as an argument. Set both once:

```bash
export RIDGEWARD_ACTOR=dispatch
export RIDGEWARD_ACTOR_SECRET='choose-a-long-secret'
ridgeward init
ridgeward auth bootstrap
ridgeward member add M-01 --name "Ana Ruiz" --role lead --joined-on 2024-11-01
ridgeward cert add --member M-01 --kind patrol --issued-on 2025-01-01 --expires-on 2027-01-01
ridgeward cert add --member M-01 --kind first_aid --issued-on 2025-01-01 --expires-on 2027-01-01
ridgeward zone add T-01 --name "North Ridge" --kind trail --difficulty black
ridgeward shift add S-01 --zone T-01 --starts-at 2026-12-25T08:00 --ends-at 2026-12-25T16:00 --min-staff 2
ridgeward shift assign S-01 M-01 --role lead
ridgeward report coverage --from 2026-12-25T00:00 --to 2026-12-26T00:00
ridgeward dashboard
```

The coverage report above exits with code 1 because the shift needs two
patrollers and only one is assigned: a negative answer is never reported
as success.

## Concepts

- **Members and certifications.** Assignment to a shift role requires the
  certifications that role demands, valid on the shift date: lead needs
  `patrol` + `first_aid`, medic needs `first_aid` + `advanced_medical`,
  patroller needs `patrol`, dispatcher needs `dispatch`.
- **Shifts.** A member cannot be rostered on two overlapping shifts, and
  inactive members cannot be assigned.
- **Incidents.** `reported -> dispatched -> on_scene -> transporting ->
  resolved`, with cancellation from any open state. Dispatch requires a
  lead member. Every transition lands on the incident timeline.
- **Equipment.** Each kind has a check interval (for example 30 days for
  toboggans and AEDs). A failed check takes the item out of service.
- **Closures.** Closing a zone records the reason and sets the zone
  status to `closed`; lifting the last active closure reopens it.
- **Reports.** Coverage gaps, expiring and expired certifications,
  incident statistics, equipment due, member workload, zone status.
- **Dispatch and care.** Response teams hold one open dispatch at a
  time; patients are coded records (no names) with triage, range-checked
  vitals, treatments, and handovers that close the care episode.
- **Avalanche, lift, search.** Control missions need an
  `avalanche_level_2` lead and a recorded result; materials move through
  an audited stock ledger that cannot go negative. Lift evacuations
  account for every chair before completion. Search areas carry
  probability and coverage; the summary weights coverage by probability.
- **Command, helicopter, permits.** One active command post per
  incident; periods close only when objectives are met or dropped.
  Flights need recorded weather inside minima and a recorded leg to
  complete. Permits close only when the whole party is accounted for;
  parties past expected return are overdue until they check in.
- **Training and payroll.** Attendance plus a passing competency
  sign-off makes a member eligible for certification. Availability
  blocks stop shift assignment; payroll is exact integer cents with
  weekly overtime at time-and-a-half.
- **Avalanche forecasting.** Regions publish bulletins with per-band
  danger ratings, named problems, and cited evidence. Publication
  needs an independent reviewer; a new bulletin supersedes the old
  one instead of overlapping it, and stale regions are reported
  before they become a briefing surprise.
- **Scheduling.** Coverage requirements by zone, role, and weekday
  feed a deterministic planner that explains every unfilled seat,
  honours availability declarations and per-role rest rules, and
  approves into real shifts only when blocking seats are filled or
  explicitly forced.
- **Equipment lifecycle.** Capital assets depreciate in exact cents
  (straight-line or declining balance), purchase orders receive into
  serialized assets, manufacturer recalls quarantine matched units
  until inspected, and disposal records gain or loss against the
  book value frozen at retirement.
- **Boundary and terrain.** Rope lines, fences, and signage are
  checked on an interval; a segment earns its `ok` status back only
  through a passing check, and an open critical repair holds it in
  `needs_repair`. Terrain-park features are inspected on a per-kind
  interval, a failed inspection closes the feature, and scheduled
  maintenance closures block reopening until a pass.
- **Debriefs and lessons.** A resolved incident is debriefed by a
  facilitator who did not lead it. Lessons and owned, dated actions
  are recorded while the debrief is held; closing needs a summary,
  a quorum, and lessons or an explicit no-lessons statement. Actions
  are reviewed independently and overdue work is reported with aging.
- **Wellness and fatigue.** Daily check-ins (sleep, fatigue,
  soreness, illness), exposure logs with exact minutes, rest-rule
  compliance over trailing windows, green/amber/red readiness with
  reasons, and lead-ordered stand-downs that block shift assignment.
  `report briefing` composes the morning attention list across
  terrain, debrief, wellness, snowmaking, facilities, K9, lifts,
  the ski school, ticketing, events, guest services, dining,
  parking, retail, tours, the kids club, the spa, the fleet
  workshop, the lodge, banquets, and loyalty; the local error journal
  (`errors list|summary|prune`) records every typed refusal.
- **Snowmaking.** Guns earn `running` only through a production run;
  runs respect a -2.0 C wet-bulb floor, per-gun overlap refusal, and
  source water draw that rolls back whole when the pond cannot cover
  it. Weather windows carry derived suitability verdicts, open
  critical service holds a gun in maintenance, and production,
  season, and utilization reports use exact integer rates.
- **Facilities and work orders.** Building systems derive service
  due dates from passing service; a failed critical system restricts
  its facility and a failed fire inspection closes it, each until a
  passing record lifts the hold. Work orders track blocked reasons,
  completion cost and note gates, and exact-cent variance against
  estimate; contractor insurance expiry gates assignment.
- **Avalanche rescue dogs.** Each dog has one active handler;
  operational status is gated on a valid avalanche-search
  certification assessed by someone other than the handler.
  Deployments go only to open incidents, injuries block deployment
  until a vet clears the dog, and readiness names every blocker.
- **Lift operations.** A lift earns `operating` only through the
  daily open: a passing pre-operation check that day, a current
  passing inspection, no open critical defect, and wind under its
  limit. Critical defects and failed critical check items force
  maintenance, a failed inspection closes the lift, and wind holds
  are exact downtime minutes against availability.
- **Ski school and rentals.** Instructors are active patrol members
  with a certification level, languages, and disciplines; bookings
  refuse instructor overlap and group-session overcapacity, price
  per student in exact cents, and keep a cancellation fee inside
  48 hours. Rental items are `rented` only while a rental is out,
  charged per started 24-hour period plus damage.
- **Ticketing and passes.** Products fix kind, validity or points,
  exact-cent price, age band, and zone scope, with per-product
  blackout dates. Sales cap channel discounts and partner
  commission, refunds are pro-rata with commission clawback, and
  every gate scan is recorded accepted or refused with its reason.

- **Events and competitions.** An event opens only with a course
  set and a course setter and safety lead assigned to different
  members; `full` is earned by capacity and handed back when a spot
  frees. Entries pay the exact-cent fee, waitlist at capacity, and
  earn bibs at check-in; results are exact integer milliseconds with
  tied ranks, and protests inside their window can amend a result
  with old and new values audited. Completing needs every confirmed
  entry resulted and no open protest; cancelling refunds every live
  entry exactly.
- **Guest services.** Lost property is claimed only by matching its
  distinguishing detail, returned only after that proof, and
  disposed only once whole-day retention elapses unclaimed, with a
  supervisor note for valuable items. Feedback severities fix exact
  response and resolution SLA hours; a complaint closes only after
  a response stands. Accessibility requests link rental inventory
  and a guide member with overlap refusal, and group visits earn
  confirmation by meeting their exact chaperone ratio, with
  exact-cent bundles and group discounts.
- **On-mountain dining.** A venue is `open` only while at least one
  menu item is available, and 86-ing the last one is refused.
  Reservations share the venue seats; tabs snapshot line prices,
  apply comps before tax and tips after it, split to exact cents,
  and earn `paid` only when payments cover the total, with
  overpayment recorded as change. Ingredient stock moves in exact
  units against par levels, and waste is priced to the cent.
- **Parking and shuttles.** A lot's EV and accessible spaces are
  subsets of its capacity, occupancy is counted from vehicles
  actually inside so `full` is earned and an exit un-fills at
  once, and exit settlement charges hourly, overstay, or the
  lost-ticket fee in exact cents. Permits bind one plate (and
  optionally one lot) inside a validity window and refund the
  days after the refund day pro-rata. Shuttle routes carry
  sequenced stops whose offsets rise with sequence, headway
  schedules, and driver-linked runs with signed delay; a tow
  closes the matching entry in the same transaction.
- **Retail shops.** A shop earns `open` only with a stocked
  active product, and discontinuing or selling out the last one
  is refused. Sales snapshot price, cost, and tax per line,
  discount before tax, both rounded half up per line, and earn
  `completed` only when payments cover the total. Returns refund
  the exact cumulative pro-rata share inside 30 days, stock moves
  only through the signed movement log, and purchase orders earn
  `partial`/`received` as units land at exact cost variance.
- **Guided tours.** Products fix kind, duration, capacity,
  per-guest price, minimum age, and ability level; departures
  snapshot capacity and duration, and confirmation is earned by a
  guide holding the kind's certifications that day, a live
  manifest, and signed waivers on every live booking. Bookings
  price group discounts and tiered cancellation fees to the cent,
  weather holds must re-earn confirmation, and cancelling a
  departure refunds every live booking in full. Avalanche kit
  issues track beacon, shovel, and probe counts with exact
  replacement fees for lost units.
- **Kids club.** Rooms earn `open` only with ratio-satisfying
  carers present and a lead among them; enrolments check exact
  age in months against programme bounds and room band, snapshot
  price and late rate, and check out only to the guardian or an
  authorised pickup, settling exact minutes and late fees.
  Incidents stand in the briefing until the parent is notified.
- **Spa and wellness centre.** A pool earns `open` only on an
  in-range latest water check that day; bookings confirm only
  with a qualified therapist on shift, an open room, in-range
  pool chemistry, and no overlap inside the turnaround buffer,
  with exact member-discount and package money.
- **Fleet workshop.** Vehicles return to `in_service` only on a
  passing daily inspection inside its validity window with no
  unresolved critical defect; service schedules fall due on
  engine hours or kilometres, whichever reaches its interval
  first, and critical work orders hold their vehicle.
- **Lodge lodging.** Properties, room types, rooms, and rate
  seasons price stays to the cent; a room earns `ready` only by
  inspected cleaning and `occupied` only by check-in, deposits
  earn confirmation, and folio charges and payments settle the
  exact balance. Overdue housekeeping and rooms out of service
  stand in the briefing.
- **Weddings and banquets.** Spaces hold an exact capacity per
  layout, packages price per head, and bookings confirm only
  with the first deposit tranche paid, an active coordinator,
  staffing at ratio, and no space or coordinator overlap.
  Overdue milestones and enquiries without a coordinator stand
  in the briefing.
- **Loyalty programme.** Tier and balance are always derived
  from rolling twelve-month earn activity and unexpired lots;
  earns carry tier and campaign multipliers under one half-up
  rounding, redemptions allocate FIFO and restore on
  cancellation, and points expiring inside 30 days or held by
  suspended and closed members stand in the briefing.

## Output and exit codes

Add `--json` before the subcommand for machine-readable output. Errors
carry a stable `error` code in JSON mode.

| Exit code | Meaning |
|---|---|
| 0 | The command answered successfully |
| 1 | Negative or partial answer (not found, domain refusal, partial import, gaps found) |
| 2 | Unusable input or environment (validation, usage, missing database) |

## Configuration

| Setting | Flag | Environment | Default |
|---|---|---|---|
| Database path | `--db` | `RIDGEWARD_DB` | `~/.ridgeward/ridgeward.db` |
| Actor | `--actor` | `RIDGEWARD_ACTOR` | none (required for mutations) |
| JSON output | `--json` | — | text tables |
| Log level | `--log-level` | `RIDGEWARD_LOG_LEVEL` | `warning` (structured JSON on stderr) |
| Error tracking | — | `RIDGEWARD_SENTRY_DSN` | off (local journal only) |

Datetimes are UTC, written as `2026-12-25T08:00`. Dates are `YYYY-MM-DD`.

## Documentation

- [Command reference](docs/commands.md)
- [Architecture](docs/architecture.md)
- [Operations runbook](docs/runbook.md)
- [Security](SECURITY.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## Licence

MIT. See [LICENSE](LICENSE).

## Health, metrics, and containers

`ridgeward health` checks database integrity, foreign keys, and schema
version with evidence attached, including recent error-tracking counts.
`ridgeward metrics` reports table counts and open-work gauges;
`--format prometheus` emits Prometheus text exposition. Error tracking
is built in and local: every refusal and unexpected failure is
journalled with its stable code, leaf command, and actor, and
`ridgeward errors list|summary|trend|prune` is the triage surface.
Setting `RIDGEWARD_SENTRY_DSN` additionally reports unexpected
internal failures to Sentry (exception type and command only; record
contents, user info, and stack-frame variables are never sent). The shipped `Dockerfile` runs as a non-root user, installs
from the committed `uv.lock`, stores the database on a `/data` volume,
and healthchecks with `ridgeward health`. See `.env.example` for the
environment variables.
