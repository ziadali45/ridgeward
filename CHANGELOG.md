# Changelog

All notable changes to Ridgeward are recorded here. The format follows
Keep a Changelog, and versions follow semantic versioning.

## [Unreleased]

### Changed

- CI runs on Ubuntu only (Python 3.11 and 3.12); astral-sh/setup-uv
  replaces the pinned pip install. Added uv lock --check, secret scan
  gate, and workflow_dispatch trigger.

## [0.22.1] - 2024-12-16

### Fixed

- Full-suite failures found after the 0.22.0 shipment: function-local
  imports hoisted to module level (the vehicle getter now lives in
  `fleet_common`, breaking the fleet import cycle), fleet leaf
  commands documented in full, and stale test expectations corrected
  (rollback audit scope, export/import kind registries at 70/54).
- Time-of-day test seeds that used fixed morning hours now seed at
  start of day UTC, so the suite passes before 08:00 UTC too.

## [0.22.0] - 2024-12-09

### Changed

- The verified-principal cache is bounded at 256 entries and clears
  wholesale at the limit instead of growing without bound.
- The sentry-sdk runtime dependency is pinned exactly in the manifest.

## [0.21.1] - 2024-12-09

### Fixed

- Split asset import suites share their autouse zone fixture again.

## [0.21.0] - 2024-12-05

### Added

- Optional Sentry error tracking: setting `RIDGEWARD_SENTRY_DSN`
  reports unexpected internal failures (exception type and command
  only, payloads scrubbed) while the local error journal remains the
  record of every refusal.
- `.editorconfig` whitespace contract, enforced by a guard test.

## [0.20.0] - 2024-11-28

## [0.19.0] - 2024-10-30

## [0.18.0] - 2024-08-28

## [0.17.0] - 2024-07-08

## [0.16.0] - 2024-05-14

## [0.15.0] - 2024-03-28

## [0.14.0] - 2024-02-01

### Added

- Error tracking completed: the journal records the full leaf
  command, `errors list` filters by actor and exit code,
  `errors summary` breaks out actors and internal errors,
  `errors trend` reports the zero-filled daily series, metrics
  gains `error_events_24h` and `internal_errors_7d` gauges, and
  `health` carries an `error_tracking` evidence block.
- `errors list --until` closes the half-open time window, summary
  groups state first/last sighting and active days, and
  `errors trend` counts days with errors and internal-error days.

### Fixed

- `errors list --command` no longer overwrites the recorded
  top-level command, which blanked journal and log attribution
  for every `errors` call.

## [0.13.0] - 2023-11-23

### Added

- Patrol-core deepening: `incident timeline-summary` exports the
  incident timeline with exact minute offsets and gaps, naming
  quiet periods over a threshold; the reported and transition
  events now stamp at their recorded times, not entry time.
- `incident ageing` lists open incidents by exact age with
  buckets, stale flags, and leadless count.
- `patient outcomes` reports the triage-by-status matrix and
  handover destination/transport mix for a report window.
- `patient follow-ups` flags open patients whose care record
  has gone quiet, including never-assessed patients.
- `dispatch load` shows per-team load, idle teams, and the
  spread a dispatcher balances against.
- `dispatch response-times` measures response against a
  target by severity, with nearest-rank p90 and breaches.
- `search gaps` ranks where remaining probability sits and
  flags unassigned high-priority areas and unverified clues.
- `avalanche path-history` shows per-path control history,
  release rates, and stale paths.
- `forecast problem-trends` tracks the avalanche problem mix
  over published bulletins with half-on-half deltas.
- `forecast danger-trends` tracks per-band danger movement
  and overall danger change over the same window.
- `observation trends` summarises weather/avalanche/snowpack
  observations and flags danger-4/5 days.
- `closure history` totals closed minutes by zone and reason
  and flags closures overdue to lift.
- `terrain closure-history` totals feature closure days and
  flags active closures past their window.
- `debrief action-ageing` buckets open actions by priority
  and overdue age, with on-time completion record.
- `debrief lesson-linkage` shows whether lessons produced
  actions and flags unlinked major/critical lessons.
- `wellness sleep-debt` totals cumulative sleep debt per
  member and flags heavy debt.
- Commerce reconciliation: a read-only `commerce` group whose
  first leaf states every trading area's stated, refunded,
  other, and net cents over one window on each area's own
  basis, footing exactly with share and refund basis points;
  a negative-net area exits 1.

- Commerce refund ageing: refunds per area bucketed by days
  since paid back, with the oldest refund stated and
  ninety-day-plus refunds exiting 1.

- Commerce discount leakage: discounts and comps per area in
  basis points of the undiscounted base, exiting 1 over a
  stated threshold.

- Commerce cancellation: lost bookings, fees kept, and
  refunds per area by service cohort, with fee-recovery
  basis points and a lost-rate threshold exit.

- Commerce payment mix: recorded payments by method and
  area with shares and averages, exiting 1 when the cash
  share passes a stated threshold.

- Commerce daily series: net cents per day per area with
  weekend split, best and worst days, and negative-day exit.

- Commerce lodge yield: occupancy, ADR, and RevPAR per
  property with stays clipped to the window.

- Commerce banquet conversion: pipeline conversion, enquiry
  share, and deposit coverage by kind, space, or package.

- Commerce loyalty movement: liability opening to closing
  with breakage and redemption basis points, footing to
  the point.

- Commerce spa yield: therapist utilisation and net per
  shift hour with turnaround counted as booked time.

- Commerce tour yield: load, empty-seat value, and net per
  capacity seat per product.

- Commerce parking yield: net per space-day per lot with
  overstay share and average stay.

- Commerce dining yield: revenue per seat-day and per cover
  with comp, waste, tip, and no-show basis points.

- Commerce retail stock cover: weeks of cover and dead
  stock at cost per shop, exiting 1 past a year of cover.

- Commerce ticket yield: net per sale by channel or product
  with scan acceptance in the totals.

- Commerce event fill: capacity fill, fee collection, and
  check-in rate per event.

- Commerce kids yield: enrolment fill against room-day
  capacity with net per place.

- Commerce school yield: lesson fill and net per teaching
  hour per instructor.

- Commerce rental yield: fleet utilisation and net per
  item-day per kind, exiting 1 on overdue items out.

- Commerce guest impact: feedback SLA and satisfaction,
  lost-property recovery, and group spend per head.

- Commerce deposit exposure: live future bookings with
  exact deposit shortfalls where a ledger exists.

- Commerce receivables ageing: open ledger balances by age
  bucket with each item stated.

- Commerce unused value: points, sessions, and permits
  guests hold unspent, with near-expiry value stated.

- Commerce pipeline: booked future revenue by service
  month and area over a stated horizon.

- Commerce lead time: booking lead days per area with
  buckets, mean, and median.

- Commerce summary: window net and open obligations in one
  answer, exiting 1 whenever any part would.

- `ops evacuation-performance`: minutes and evacuees per
  chair per event; exits 1 on in-progress evacuations a
  day old or more.
- `ops mutual-aid-lead-times`: lead time and outcomes by
  agency; exits 1 on open requests past their needed-by
  time.
- `ops volunteer-retention`: hours, onboarding completeness,
  and quiet attrition per volunteer; exits 1 on drifting
  or incompletely onboarded active volunteers.
- `ops radio-channel-health`: check quality and recency per
  channel; exits 1 when an active channel's latest check
  was unreachable or has gone stale.
- `ops k9-training-consistency`: training minutes versus
  the weekly pro-rata target per dog; exits 1 when an
  operational dog falls under target.
- `ops schedule-plan-risk`: unfilled seats by plan and role
  with force-approved plans named; exits 1 on gaps in
  approved or imminent plans.
- `ops training-throughput`: sessions, seat use, attendance,
  and scores by certification kind; exits 1 when attendance
  falls under seventy percent.
- `ops member-hours-equity`: assigned minutes and share per
  active member with the max/min spread; exits 1 when the
  load concentrates on one member.
- `ops shift-fill-rate`: assigned seats versus minimum
  staffing by zone; exits 1 when a live shift starts
  below its minimum.
- `ops cert-expiry-forecast`: certification expiry forecast
  with sole-holder risk per kind; exits 1 on expired
  credentials or a capability resting on one person.
- `ops fleet-maintenance-forecast`: scheduled maintenance
  by due date and remaining kilometres; exits 1 when any
  record is overdue by either measure.
- `ops fleet-parts-labour-mix`: parts versus labour spend
  per vehicle with the implied labour rate; exits 1 on
  labour-heavy vehicles.
- `ops fleet-work-backlog`: open workshop orders aged by
  priority; exits 1 on critical work over a week old or
  any order open longer than thirty days.
- `ops fleet-fuel-anomalies`: fill-to-fill consumption
  segments against each vehicle's median; exits 1 on
  segments above one and a half times the median.
- `ops fleet-cost-per-hour-trend`: monthly fuel and labour
  cost per engine hour with month-on-month change; exits 1
  when the rate rises more than a quarter.
- `ops procurement-vendor-scorecard`: promised lead time,
  fill rate, and overdue orders per vendor; exits 1 on
  orders past expected date with units outstanding.
- `ops asset-warranty-horizon`: warranty expiry forecast
  with purchase value at risk; exits 1 when a live asset's
  warranty has already expired.
- `ops facility-inspection-forecast`: inspection due
  forecast per facility and kind, with uninspected
  facilities named; exits 1 on overdue or latest-failed.
- `ops facility-cost-variance`: estimate accuracy on
  completed facility work by category; exits 1 when a
  category lands more than a fifth over estimate.
- `ops facility-backlog-value`: open facility work valued by
  priority with blocked, overdue, and unassigned counts;
  exits 1 on blocked or overdue urgent orders.
- `ops snow-gun-idle`: days since each gun's last completed
  run; exits 1 on ready guns idle past the threshold or
  that have never completed a run.
- `ops snow-wetbulb-bands`: efficiency split by wet-bulb
  band; exits 1 when warm-band snow costs at least half
  again the cold-band rate per centimetre.
- `ops snow-plan-adherence`: planned versus actual start,
  duration, and water per gun; exits 1 when water variance
  exceeds a quarter of plan.
- `ops snow-source-endurance`: days of water remaining per
  source at its recent draw net of refill; exits 1 under
  three days or below the low-level mark.
- `ops snow-gun-efficiency`: water and energy per centimetre
  of snow per gun; exits 1 when a gun exceeds the stated
  litres-per-centimetre ceiling.
- `ops lift-capacity-exposure`: rider places offered and lost
  to holds from rated capacity and exact minutes; exits 1
  when a lift loses a tenth of its scheduled places.
- `ops lift-inspection-forecast`: due-date forecast per lift
  and inspection kind, with never-inspected kinds named;
  exits 1 on overdue or latest-failed inspections.
- `ops lift-check-reliability`: per-lift pre-operation check
  pass rates with critical-failure totals; exits 1 on a failed
  latest check or a pass rate under ninety percent.
- `ops lift-defect-aging`: open lift defects aged into buckets
  by severity, with future-dated reports named separately;
  exits 1 on defects open longer than thirty days.
- `ops lift-downtime-pareto`: hold downtime by reason with exact
  minutes, share, and cumulative share; exits 1 when a single
  reason owns at least half of the window's downtime.
## [0.12.0] - 2023-05-17

### Added

- Lodge lodging (schema 42): properties, room types, rooms,
  and rate seasons pricing stays to the cent, rooms earning
  `ready` only by inspected cleaning and `occupied` only by
  check-in, deposits earning confirmation, exact folio
  charges and payments, tiered cancellation and no-show
  settlement against the deposit held, and summary, occupancy,
  revenue, and housekeeping reports under `lodge`.
- Weddings and banquets (schema 43): event spaces with an
  exact guest capacity per layout (seated, standing, theatre,
  cabaret) and an exact-cent rental, starting closed with
  maintenance returning through closed; packages with an
  exact-cent per-head price, a minimum guest count, and
  inclusions; member-linked coordinators with specialties;
  bookings snapshotting rental, per-head price, and minimum,
  confirmed only as an earned state (first deposit tranche
  paid, coordinator assigned and active, staffing at the
  exact server/bartender/chef ratios, space open and holding
  the layout, no space or coordinator overlap), with a
  25/50/25 deposit schedule in exact cents and cancellation
  tiers at 180/90/30 days settled against what was paid;
  per-head menu upgrades moving totals to the cent, menu
  tastings before the event day, vendor coordination at
  exact fees, dated timeline milestones, staffing plans
  against ratio, a final invoice settled only when the event
  completed and payments equal the total, and summary,
  revenue, and pipeline reports under `banquet` (25 leaves).
- Loyalty and membership programme (schema 44): tiers with
  exact threshold points, earn multiplier in basis points, and
  benefit sets, two active tiers never sharing a threshold;
  member accounts optionally linked to one active ticket pass,
  tier and balance always derived from rolling twelve-month
  earn activity and unexpired lots, downgrading at once when
  the window rolls; a reward catalogue with exact points cost,
  cent value, and snapshotted minimum-tier gates; bonus
  campaigns over exact date windows that never stack; point
  earn lots from exact spend or base points with tier and
  campaign multipliers under one half-up rounding and
  calendar-month expiry; FIFO redemptions earned only against
  sufficient unexpired balance, allocations recorded and
  restored on cancellation; and statement, summary, tier,
  liability, and expiry reports under `loyalty` (25 leaves).
  Problem reports exit 1.
- Lodge, banquet, and loyalty registers join the shared
  surfaces: export and import kinds behind earned-status gates
  (no live reservations, bookings, or points travel), dashboard
  counts, metrics gauges for overdue housekeeping and
  milestones and expiring or suspended-held points, and
  morning-briefing attention.

## [0.11.0] - 2023-01-18

### Added

- Childcare and kids club (schema 39): rooms in zones for one age
  band (infant, toddler, preschool, junior) with capacity capped
  by the band and `open` earned by ratio-satisfying carers present
  with a lead among them; half- and full-day programmes with
  exact-cent price, exact age bounds in months, session windows
  in minutes after midnight, and a late fee per started 15
  minutes; enrolments checking exact age in whole calendar
  months against programme bounds and room band, snapshotting
  price, window, and late rate, with sibling discounts of 10 then
  15 percent in exact cents, guardian, authorised pickups,
  allergies, and medical notes; member-linked carers holding
  first aid (leads also advanced medical) whose sign-out cannot
  strand present children below ratio; check-in gated by the
  same ratio cover and check-out only to the guardian or an
  active authorised pickup, settling exact minutes present and
  late fees; an incident and illness log with audited parent
  notification; and summary, attendance, ratio, and revenue
  reports under `kids` (26 leaves). Problem reports exit 1.
- Spa and wellness centre (schema 39): treatment rooms by zone
  and kind with exact capacity, starting closed, maintenance
  returning through closed, and pool opening earned by an
  in-range latest water check that day; treatments with exact
  duration minutes, exact-cent price, one required therapist
  qualification, and contraindications a guest must not attest;
  member-linked therapists with qualifications and an exact
  turnaround buffer, and shift windows that never overlap;
  bookings snapshotting duration, price, and buffer, confirmed
  only as an earned state (qualified therapist on shift for
  treatment plus buffer, room open, pool chemistry in range,
  no overlap inside the buffer), with exact member-discount
  and package-redemption money, cancellation tiers at 48/24
  hours, and a 75 percent no-show fee; session packages with
  exact remaining counts, expiry, guest and treatment scope,
  and sessions returned only on 24-hour notice; retail add-ons
  moving booking totals to the cent; pool water checks in
  exact chlorine and pH tenths, out-of-range chemistry closing
  an open pool in the same transaction; and summary, revenue,
  utilisation, and quality reports under `spa` (25 leaves).
  Problem reports exit 1.
- Vehicle and groomer fleet workshop (schema 39): exact
  forward-only meter readings; recurring service schedules by
  engine-hour and kilometre intervals with due state derived
  from the register meters, completions advancing baselines at
  exact cost, and a service-due attention report; work orders
  with exact-cent parts lines and exact-minute labour lines
  whose closure is earned only when both sides are recorded or
  explicitly declared none; fuel logs carrying engine hours and
  a consumption report per hour and per 100 km in exact scaled
  integers; daily inspections recording every check item once
  with defect severities, a derived verdict, critical defects
  pulling vehicles out of service in the same transaction, and
  return to service earned by a current passing inspection;
  tyre and track wear in tenths of a millimetre with derived
  ok/worn/critical state; operator licences per vehicle kind
  and timed assignments refusing operator and vehicle overlaps;
  and availability (every hold named) and cost reports under
  `fleet` (24 new leaves). Problem reports exit 1.

## [0.10.0] - 2022-10-24

### Added

- Kids, spa, and fleet integration: `kidsrooms`,
  `kidsprogrammes`, `sparooms`, `spatreatments`, `spatherapists`,
  `fleetservices`, and `fleetlicences` export and import behind
  earned-status gates (closed rooms and active registers only;
  no live enrolments, bookings, or work orders travel, and fleet
  vehicles keep the established `vehicles` kind); dashboard
  counts and metrics gauges for enrolments, present children,
  unnotified incidents, open pools without a water check, live
  spa bookings, vehicle states, open and critical fleet work,
  overdue service, and open inspections; and briefing attention
  for kids ratio breaches and unnotified incidents, unchecked
  open pools and unconfirmed spa bookings, and overdue fleet
  service with critical open work orders.
- Parking, retail, and tour integration: `lots`, `routes`,
  `shops`, `retailproducts`, and `tourproducts` export and import
  as registers behind earned-status gates (a shop imports closed
  or seasonal, a retail product active with zero stock, a tour
  product active; lots and routes import as recorded, with no
  live occupancy, sales, or bookings), dashboard counts and
  metrics gauges for the three areas, and morning-briefing
  attention for full lots, open lot incidents, low stock, overdue
  purchase orders, weather holds, and unsigned waivers. Export
  field tuples moved to `export_fields` and register importer
  declarations to `transfer_registers` at those seams.

- Parking and shuttle transport (schema 36): lots in zones whose EV
  and accessible spaces are subsets of capacity, with exact-cent
  hourly, overstay, and lost-ticket rates, grace and max-stay
  minutes, and occupancy derived from live entry scans so `full` is
  earned and an exit un-fills at once; season, day, and employee
  permits bound to one plate and optionally one lot, active only
  inside validity, with pro-rata refunds of the days after the
  refund day; entry scans that bind the covering permit, refuse
  duplicate plates and full space kinds, and settle hourly base,
  per-started-hour overstay, or the flat lost-ticket fee at exit;
  shuttle routes with sequenced stops whose offsets rise with
  sequence, headway schedules per day kind, and driver-linked runs
  with passenger counts and signed delay; lot incidents whose tow
  outcome closes the matching entry in one transaction; and
  summary, occupancy, revenue, and shuttle reports under `parking`
  (25 leaves), problem reports exiting 1.
- Retail shops (schema 37): shops by kind and zone whose `open`
  status is earned by at least one stocked active product
  (discontinuing the last one is refused, closing over open
  sales is refused), products with exact-cent price and cost,
  per-product tax in basis points, exact stock, and reorder
  points with low-stock shortfalls; sales with price, cost, and
  tax snapshotted per line, whole-percent discounts capped at
  50 with a reason past the staff rate, discount before tax and
  both rounded half up per line, stock taken as lines are rung
  up so it never goes negative, and `completed` earned only
  when payments cover the total with cash change recorded and
  other methods capped at the balance; voids that restore stock
  and refuse once paid; returns and exchanges inside a 30-day
  window refunding the exact cumulative pro-rata share of the
  line total, restockable units back on the shelf and damaged
  units booked as shrinkage; stock counts with exact variance
  and a signed movement log; suppliers and purchase orders
  received in part at exact cost variance with earned
  `partial`/`received` status; and summary, revenue-and-margin
  by shop/category/day, and shrinkage reports under `retail`
  (25 leaves). Problem reports exit 1.
- Guided tours and snowcat tours (schema 38): tour products by kind
  (snowcat, guided ski, snowshoe, night) with exact duration
  minutes, capacity, per-guest price in cents, minimum age, and
  required ability level; departures snapshotting capacity and
  duration with a member-linked guide and, for snowcat tours, an
  in-service snowcat vehicle, guide and vehicle overlaps refused;
  confirmation earned only with a guide holding the kind's
  certifications valid on the departure date, a live manifest, and
  signed waivers on every live booking, weather holds returning
  through scheduled so confirmation is re-earned, and departure
  cancellation refunding every live booking in full; bookings with
  ability and youngest-age attestation, exact-cent group discounts,
  tiered cancellation fees, check-in and no-show settlement;
  per-booking avalanche equipment issues tracking beacon, shovel,
  and probe counts issued, returned, and lost at exact replacement
  cents; an incident and turnaround log; and summary, revenue,
  occupancy, and guide-load reports under `tour` (24 leaves).
  `full` is derived from capacity, and problem reports exit 1.

## [0.9.0] - 2022-09-19

### Added

- Events and competitions (schema 33): an event register (race,
  freestyle, enduro, festival, clinic) with zone, start and end,
  exact-cent entry fee, and capacity, opening only with a course set
  and a course setter and safety lead assigned to different members;
  entries categorised by age on the start date and sex, paying the
  fee exactly, waitlisted at capacity with promotion and full refund
  on withdrawal, and bibs issued at check-in; results in exact
  integer milliseconds with DNF/DQ/DNS, tied ranks, exact gaps, and
  category podiums; protests inside a timed window whose upheld
  decision amends a result with old and new values audited; and
  summary, entries, results, and revenue reports under `event`
  (24 leaves). `full` and `completed` are earned, cancelling refunds
  every live entry exactly, and problem reports exit 1.
- Guest services (schema 34): a lost-and-found register (kind,
  zone, found time, storage location, distinguishing detail) where
  claims must match the recorded detail, returns are earned by a
  proof-matched claim, disposal is earned by whole-day retention
  elapsing unclaimed, and valuable items need a supervisor note to
  leave storage; guest feedback and complaints by channel,
  category, and severity with exact response/resolution SLA hours,
  first-response recording, three-level escalation, and earned
  close (complaints need a response and a 1-5 satisfaction score);
  accessibility requests (adaptive lesson, sit-ski, adaptive
  equipment, guided tour) linking rental inventory by code and a
  guide member, with overlapping guide/inventory bookings refused;
  group visits (school, corporate, community, club) with exact
  chaperone ratios gating confirmation and exact-cent lunch and
  equipment bundles with group discounts; and summary, SLA,
  retention, and satisfaction reports under `guest` (26 leaves).
  Problem reports exit 1.
- On-mountain dining (schema 35): venues by kind and zone whose
  `open` status is earned by at least one available menu item
  (86-ing the last one is refused), service menus with exact
  minute windows, and items with exact-cent prices, allergen and
  dietary sets, and 86'd availability; reservations whose
  overlapping parties share the venue seats, with cancellation
  reasons and no-show history following the guest name; tabs with
  price-snapshotted lines, comps before tax and tips after it,
  tax in basis points rounded half up per tab, exact-cent bill
  splitting with remainder cents first, and `paid` earned only
  when payments cover the total with overpayment recorded as
  change; ingredient inventory in exact units with par levels,
  signed stock movements, and a waste/spoilage log priced to the
  cent; member-linked venue roster shifts with overlap refusal;
  and summary, revenue-by-venue/day with covers, and waste
  reports under `dining` (28 leaves). Problem reports exit 1.

- Round-09 integration: events, venues, menu items, lost items, and
  groups export and import through the shared register contract,
  with earned-status gates refusing to fabricate an opened or
  running event, an open venue, a claimed or disposed lost item, or
  a confirmed group; the dashboard counts open and running events,
  open venues and tabs, unclaimed lost property, open complaints,
  and overdue SLAs; metrics gauge running events, open venues, and
  open complaints; and the morning briefing names events running on
  the day, feedback past its SLA deadlines, stored property at or
  past retention, accessibility requests waiting for a guide, and
  venues closed while live reservations or open tabs stand.

## [0.8.0] - 2022-08-08

### Added

- Actor authentication and role authorization (schema 29),
  fail closed: `auth bootstrap` creates the first admin and is the
  only mutation allowed before it; afterwards every mutation
  requires an authenticated actor (`--actor` plus a secret from
  `RIDGEWARD_ACTOR_SECRET`, never argv) with a mutating role.
  `auth add|list|disable|enable|rotate|whoami` manage credentials
  (admin-only except self-rotation; the last enabled admin cannot
  be disabled). Secrets are salted PBKDF2-HMAC-SHA256 hashes,
  never stored, rendered, logged, or audited. Reads stay open to
  anyone who can open the database file; see SECURITY.md.

- Ticketing and passes (schema 30): pass products (day, multi-day,
  season with a refund cutoff, and points) with exact-cent prices,
  age bands checked at sale, and all-zone or single-zone scope;
  per-product blackout dates; entry gates with a points cost and a
  duplicate-scan window; sales by window, online, and partner
  channels with capped discount percents and partner commission in
  exact cents; pro-rata refunds by unused days or remaining points
  with commission clawback; gate scans recorded accepted or
  refused with stable reasons (expired, suspended, lost, refunded,
  not yet valid, blackout, wrong zone, points exhausted, duplicate,
  gate closed); and summary, revenue, gate, expiring, and
  points-liability reports under `ticket`. Twenty-five leaves;
  refused scans and problem reports exit 1.
- Lift operations (schema 31): lift register by zone and kind with
  capacity, length, vertical, carriers, and a per-lift wind limit;
  daily pre-operation checks over eight items whose critical failures
  drop the lift to maintenance and block opening; defects whose
  critical severity forces maintenance (stopping a running day) and
  whose last resolution frees standby; monthly/annual inspections
  with exact next-due dates, overdue blocking, and failed inspections
  closing the lift until a pass; operating days opened only through
  the check/inspection/defect/wind gates, with wind holds as exact
  downtime minutes; and ops-summary, downtime with
  availability_pct_x100, and wind-hold reports. Twenty-four new
  `lift` leaves beside evacuation; problem reports exit 1.
- Ski school and rentals (schema 32): member-linked instructors
  with certification level, languages, and disciplines (only active
  members, race coaching at level2+); lesson products (group,
  private, kids, race) with exact per-student cent pricing; bookings
  with instructor-overlap and group-session capacity refusal, named
  students with guardian rules for minors, and a 48-hour free
  cancellation policy with exact fee/refund cents; a rental fleet
  (skis, boots, poles, helmet, snowboard) with booking-linked or
  walk-in rentals charged per started 24-hour period, damage
  reports, and overdue surfacing; and summary, revenue by
  product/day, instructor workload, and overdue reports under
  `school` (25 leaves). Problem reports exit 1.
- Integration of the three new areas: export kinds `lifts`,
  `instructors`, `lessonproducts`, `rentalitems`, `ticketproducts`,
  and `gates`; register imports for the same kinds with earned
  statuses refused rather than fabricated (standby lifts, active
  instructors on existing active members, active lesson and ticket
  products, and available rental items only; gates import open or
  closed as recorded); dashboard counts for operating, maintenance,
  and closed lifts, open critical lift defects, active instructors,
  bookings today, overdue rentals, active passes, and refused scans
  today, with metrics gauges for operating lifts, overdue rentals,
  and active passes; and morning-briefing attention items for lifts
  in maintenance or closed, inspections not current, open critical
  defects, overdue rentals, and refused gate scans.

## [0.7.0] - 2022-07-06

### Added

- Snowmaking operations (schema 26): snow guns by zone with earned
  running status, water sources with audited draw/refill adjustments
  and low-level surfacing, forecast weather windows with derived
  suitability verdicts, production runs (planned against windows,
  started, completed, cancelled, or recorded after the fact) with
  overlap refusal, a -2.0 C wet-bulb floor, source water draw, and
  exact integer flow/efficiency rates, gun service tasks whose open
  critical work holds a gun in maintenance, and production, season,
  utilization, and summary reports under `snowmaking` (27 leaves).
- Base facilities and work orders (schema 27): facilities with zone,
  capacity, and status holds; building systems whose service due dates
  derive from passing service records (a failed critical system --
  heating, water, electrical, fire alarm -- restricts its facility
  until fixed); work orders with member/contractor assignment,
  blocked reasons, completion cost/note gates, exact-cent and
  basis-point variance, overdue and aging reports; inspections where
  a failed fire inspection closes the facility until a passing
  reinspection; contractors with validated contacts and insurance
  expiry gating assignment; and summary, spend, and contractor
  workload reports. Twenty-five `facility` leaves; problem reports
  exit 1.
- Avalanche rescue dog (K9) programme (schema 28): dog register with
  one active handler per dog and terminal retirement, independently
  assessed certifications gating operational status, weekly training
  minutes against a target, deployments to open incidents with
  substitute-handler reasons and overlap refusal, veterinary visits
  with injury blocking until cleared, exact weight logs, and
  readiness, summary, and handler-workload reports under `k9`.
  Twenty-four leaves; problem reports exit 1.
- Integration of the three new areas: export kinds `snowguns`,
  `snowsources`, `snowruns`, `facilities`, `workorders`,
  `contractors`, `dogs`, and `deployments`; register imports for
  snow guns (ready only), snow sources, facilities (open only),
  contractors, and dogs (training or rest only), with earned
  statuses refused rather than fabricated; dashboard counts and
  metrics gauges for running guns, low sources, overdue service and
  work, restricted/closed facilities, expired contractor insurance,
  operational dogs, and open deployments; and morning-briefing
  attention items for low sources, overdue gun service, work
  orders, and inspections, expired insurance, and overdue vet
  visits.

## [0.6.0] - 2022-06-18

### Added

- Boundary and terrain-park management (schema 23): boundary segments
  with interval checks and repair tasks (a passing recheck gates repair
  completion, an open critical repair holds a segment at needs_repair),
  terrain-park features with per-kind inspection cadence and scheduled
  maintenance closures, plus terrain summary and per-zone readiness
  reports under `terrain`.
- Incident debrief and lessons-learned workflow (schema 24):
  debriefs of resolved/cancelled incidents facilitated independently
  of the incident lead, attendees with attendance and a closing
  quorum, lessons recorded only while held, owned follow-up actions
  with evidence/reason terminal gates, independent progress reviews
  with blocked/stale surfacing, and summary, coverage, and
  facilitator-load reports under the `debrief` command group.
- Member wellness/fatigue management (schema 25): daily check-ins
  (unique per member+date, resubmission updates), field exposure logs
  with exact minutes and integer-tenths temperature, fatigue flags,
  rest compliance against rest rules, green/amber/red readiness,
  lead-ordered stand-downs that block shift assignment, and a wellness
  summary. Twenty `wellness` leaves; problem reports exit 1.
- Cross-area integration: export kinds for segments, features,
  repairs, lessons, debriefs, actions, stand-downs, check-ins,
  exposure, and the error journal; import kinds for segments,
  features, check-ins, stand-downs, and actions (earned statuses
  refuse to import); dashboard and metrics counts for the new areas;
  and `report briefing`, a morning attention list composing the
  terrain sweep, overdue debrief work, fatigue flags, missing
  check-ins, and active stand-downs.
- Local error journal (schema 22): every typed CLI refusal is recorded
  with its stable code, command, and exit code; `errors list`,
  `errors summary`, and audited `errors prune` expose it. No record
  contents are stored and nothing leaves the database file.
- Release workflow building sdist/wheel and a smoke-tested container
  for version tags (artifacts only, nothing published), plus Compose
  and devcontainer definitions.

### Changed

- Purchase-order listing batches its line query instead of fetching
  per order; asset-code allocation reads existing suffixes once
  instead of probing candidate by candidate; production type
  narrowing uses checked extraction instead of `assert`.

- Thin CLI handlers in the asset, billing, forecast, permit, and
  schedule areas are declared as data through shared handler
  factories instead of repeated wrapper functions; duplication
  ceilings ratcheted down to the new measure.
- Coverage floor raised from 93 to the measured 95 percent; the
  lockfile refreshed to the current package version so locked
  installs work again.

## [0.5.0] - 2022-05-10

### Added

- Export kinds for the new areas: `bulletins` (the published record
  with overall danger and label), `requirements` (weekdays as the CLI
  comma list), and `assets` (register inputs plus lifecycle status),
  in JSON and CSV. The dashboard now counts current, danger
  (level 3+), and stale forecast regions, unfilled and blocking seats
  in the latest draft schedule plan, quarantined assets, open
  recalls, and overdue purchase orders; its exit code stays 0.
- Import kinds for `requirements` and `assets`, round-tripping their
  exports in JSON and CSV with per-row savepoints and loud failures.
  Suspended requirements keep their status; assets in any lifecycle
  state other than `in_service` refuse to import.

- Avalanche forecasting: forecast regions (suspension blocks
  publication), bulletin drafting with a 72-hour validity cap,
  per-elevation-band danger ratings with trends, named avalanche
  problems with canonical aspects, and cited snowpack/weather
  evidence. Publication requires an independent reviewer, at least
  one rating, a problem or an explicit no-problem statement, and
  evidence; overlapping bulletins are refused in favour of
  supersession, which links the replacement to the retired bulletin.
  Reports cover the current bulletin and public summary per region,
  a region-by-band danger matrix, problem mix, stale regions with
  72-hour coverage, bulletin diffs for handover, cloning a bulletin
  forward without its evidence, and an expiry sweep.
- Patrol scheduling optimizer inputs and planning: coverage
  requirements by zone, role, weekday or date range, and priority;
  member availability declarations with conflict refusal; per-role
  rest rules with a seeded global default; and a deterministic greedy
  planner that stores per-seat candidate explanations, fairness and
  coverage reports, gap reporting, and approval into real shifts
  (blocked by unfilled high/critical seats unless forced).
- Equipment lifecycle: a capital asset register linked to equipment and
  zones, exact-cent straight-line and declining-balance depreciation
  schedules with as-of book values and portfolio reporting, purchase
  orders with line-level receiving that registers serialized assets,
  manufacturer recall notices that quarantine matched assets until
  inspected, warranty claims bounded by each asset's warranty window,
  and retirement/disposal with gain/loss against book value.

### Changed

- Duplication gate is green again: insert-and-audit and keyword flag
  building are shared homes, validation/timeutil are namespace
  imports, and ceilings ratcheted down to the deduped measures.
- Invoice listing uses grouped totals in one query instead of
  per-invoice fetches; migration SQL is split by complete
  statements; export files are written owner-only (0600).
- Direct shift assignment honours declared schedule
  unavailability, the same declarations the planner reads.

## [0.4.0] - 2022-04-06

### Added

- Incident command system: command posts (one active per incident),
  multi-agency role assignment with relief, operational periods with
  objectives that must be met or dropped before closing, and resource
  orders that block demobilization while open.
- Helicopter operations: landing zones with weight limits, flight
  requests gated on recorded weather minima, decline reasons, and
  hoist/short-haul/landing legs with load limits; rescue and medevac
  flights cannot complete without a recorded leg.
- Backcountry permits and trailhead registers: per-day party
  capacity, whole-party accounting with partial returns, and overdue
  detection with a mark-overdue sweep.
- Duplication gate in CI (`scripts/check_duplication.py`) with
  ratcheting ceilings; the gate is currently red on repeated-block
  counts after this release's growth and is reported as red.

### Changed

- Split oversized modules at real seams: field handlers into ground
  and billing handlers, rate cards and payments out of billing,
  exports out of transfer, alert lifecycle out of telemetry, and a
  shared `records.code_getter` for fetch-by-code wrappers.
- Deeper tests: transaction failure injection, seeded fuzz over
  parsers/money/CLI input, exhaustive listing past the page size,
  documented commands executed end to end, and structural guards
  (documented flags vs parser, import hygiene, single version source).

## [0.3.0] - 2022-03-23

### Added

- Weather stations and telemetry readings; threshold crossings (wind,
  extreme cold, low battery, heavy snowfall) raise alerts in the same
  transaction, with an acknowledge/resolve lifecycle.
- Snowpack pits with non-overlapping layers bounded by pit depth,
  stability tests with result/depth consistency rules, and profile
  summaries flagging weak layers and propagation.
- Trail grooming runs (one in progress per trail, snowcat/loader and
  in-service checks, pass/fuel completion record) and weekly plans.
- Vehicle fleet with maintenance scheduling by date or odometer,
  completion costs in exact cents, fuel logs, and forward-only
  odometer rules.
- Radio channels (unique live frequencies, restricted-channel
  discipline), a communications log where emergency/medical traffic
  must name its incident, and member radio checks.
- Incident cost recovery: rate cards, draft invoices with snapshotted
  line rates, issue/due dates, payments that cannot exceed the
  balance, void rules, and overdue reporting. All money is integer
  USD cents.
- Volunteer program: activation requires orientation, waiver, and an
  emergency contact; hours are bounded per day and recognition tiers
  derive from total hours.
- Safety campaigns and signage: inspections drive sign condition and
  status, next-due dates derive from the last inspection, and overdue
  inspections are reported.
- Export/import for stations, vehicles, and volunteers; exports for
  signs, invoices, and alerts; dashboard covers the new areas.
- Schema migrations 12-15 (`migrations_field`).

### Changed

- Duplication pass: audit writes route through `Store.audit`, insert
  and list mechanics share one home in `records`, optional-choice and
  search-pattern validation are shared, and signatures/value tuples
  pack at natural width. No behaviour change intended.

## [0.2.1] - 2022-05-05

### Changed

- Schema migrations split by era (`migrations_core`, `migrations_ops`)
  so no module exceeds the size cap; migration SQL is byte-identical.

## [0.2.0] - 2022-03-11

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

## [0.1.0] - 2022-02-24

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
