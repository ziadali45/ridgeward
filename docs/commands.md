# Command reference

Global flags come before the subcommand:

```
ridgeward [--db PATH] [--actor NAME] [--json] <command> ...
ridgeward --version
```

Mutations require an authenticated actor: `--actor` or
`RIDGEWARD_ACTOR`, plus the actor's secret in `RIDGEWARD_ACTOR_SECRET`
(never an argument). `auth bootstrap` creates the first admin; until
then mutations are refused. Roles: `viewer` may not mutate,
`operator` may mutate, `admin` may also manage credentials. Exit
codes: 0 success, 1 negative or partial answer, 2 unusable input or
environment (including authentication and authorization refusals).

## Setup and overview

| Command | Purpose |
|---|---|
| `init` | Create or migrate the database |
| `dashboard` | Operational snapshot counts |
| `audit list [--entity E] [--limit N]` | Recent audit entries, newest first |
| `errors list [--code C] [--command C] [--actor A] [--exit-code N] [--since T] [--until T] [--limit N]` | Recent journalled error events, newest first; the time window is half-open (`--since` inclusive, `--until` exclusive) |
| `errors summary [--days N]` | Error counts by code, command, and actor with first/last sighting and active days per group; internal errors broken out (exit 1 when any) |
| `errors trend [--days N]` | Daily error counts with quiet days zero-filled, plus days-with-errors and internal-error days (exit 1 when any) |
| `errors prune --older-than-days N` | Delete old error events (audited) |

## Actor credentials

Secrets travel only through `RIDGEWARD_ACTOR_SECRET` (current) and
`RIDGEWARD_ACTOR_SECRET_NEW` (new), or a TTY prompt — never argv.

| Command | Purpose |
|---|---|
| `auth bootstrap` | Create the first admin credential; refused once any credential exists |
| `auth add ACTOR --role admin\|operator\|viewer` | Admin adds a credential (secret from `RIDGEWARD_ACTOR_SECRET_NEW`) |
| `auth list` | List credentials with roles and enabled state (never secrets) |
| `auth disable ACTOR` | Admin disables a credential (the last enabled admin is protected) |
| `auth enable ACTOR` | Admin enables a credential |
| `auth rotate ACTOR` | Rotate a secret (own, or anyone's as admin; new secret from environment) |
| `auth whoami` | Show the authenticated actor and role, or bootstrap state |

## Members and certifications

| Command | Purpose |
|---|---|
| `member add CODE --name N --role R [--status S] [--phone P] [--email E] [--joined-on D] [--notes T]` | Add a member |
| `member list [--status S] [--role R] [--search T] [--limit N]` | List members |
| `member show CODE` | One member with certifications |
| `member update CODE [--name N] [--role R] [--status S] [--phone P] [--email E] [--notes T]` | Update fields |
| `cert add --member CODE --kind K --issued-on D --expires-on D [--issuer I] [--cert-number N]` | Record a certification |
| `cert list [--member CODE]` | List certifications |

Roles: `patroller`, `medic`, `dispatcher`, `lead`, `candidate`.
Statuses: `active`, `leave`, `inactive`.
Certification kinds: `patrol`, `first_aid`, `advanced_medical`,
`avalanche_level_1`, `avalanche_level_2`, `rope_rescue`,
`lift_evacuation`, `dispatch`.

## Zones

| Command | Purpose |
|---|---|
| `zone add CODE --name N --kind K [--difficulty D] [--status S] [--elevation-m M] [--notes T]` | Add a zone |
| `zone list [--status S] [--kind K] [--search T]` | List zones |
| `zone show CODE` | One zone |
| `zone status CODE STATUS` | Set `open`, `hold`, or `closed` |

Kinds: `trail`, `lift`, `bowl`, `road`, `building`, `terrain_park`.
Difficulties: `green`, `blue`, `black`, `double_black`, `unrated`.

## Shifts

| Command | Purpose |
|---|---|
| `shift add CODE --zone Z --starts-at T --ends-at T [--min-staff N] [--notes T]` | Add a shift (max 16 hours) |
| `shift list [--zone Z] [--status S] [--from T] [--to T]` | List shifts |
| `shift show CODE` | One shift with its roster |
| `shift status CODE STATUS` | `planned`, `confirmed`, `completed`, `cancelled` |
| `shift assign SHIFT MEMBER --role R` | Assign, enforcing certification and overlap rules |
| `shift assignment-status SHIFT MEMBER STATUS` | `assigned`, `confirmed`, `declined`, `completed`, `no_show` |

Assignment roles and required certifications (valid on the shift date):
`lead` = patrol + first_aid, `patroller` = patrol,
`medic` = first_aid + advanced_medical, `dispatcher` = dispatch.

## Incidents

| Command | Purpose |
|---|---|
| `incident report CODE --title T --severity S [--reported-at T] [--zone Z] [--mechanism M] [--patient-count N] [--lead MEMBER] [--description T]` | Report an incident |
| `incident list [--status S] [--severity S] [--zone Z]` | List incidents |
| `incident show CODE` | One incident with its timeline |
| `incident advance CODE STATUS [--at T] [--note T]` | Move along the state machine |
| `incident lead CODE MEMBER` | Assign the lead |
| `incident note CODE TEXT` | Add a timeline note |
| `incident timeline-summary CODE [--gap-threshold-minutes N]` | Timeline export with exact minute offsets from report, gaps between events, longest gap, and quiet periods over the threshold (default 60); exits 1 while any quiet period exists |
| `incident ageing [--as-of T] [--stale-after-minutes N]` | Open incidents oldest first with exact age minutes, age buckets, stale flags at/over the threshold (default 240), and leadless count; exits 1 while any are stale |

Severities: `minor`, `moderate`, `serious`, `critical`.
States: `reported -> dispatched -> on_scene -> transporting -> resolved`,
plus `cancelled` from any open state. Dispatch requires a lead.

## Equipment

| Command | Purpose |
|---|---|
| `equipment add CODE --name N --kind K [--zone Z] [--serial S] [--last-checked-on D]` | Add an item |
| `equipment list [--status S] [--kind K] [--zone Z]` | List items |
| `equipment show CODE` | One item with check history |
| `equipment check CODE pass\|fail [--checked-on D] [--checker MEMBER] [--note T]` | Record a check; `fail` exits 1 |
| `equipment retire CODE` | Retire from service |

Kinds: `toboggan`, `aed`, `oxygen`, `radio`, `splint_kit`,
`avalanche_kit`, `rope_kit`, `snowmobile`, `backboard`, `first_aid_kit`.

## Observations and closures

| Command | Purpose |
|---|---|
| `observation add --kind K --summary T --observer NAME [--observed-at T] [--zone Z] [--temperature-c N] [--wind-kph N] [--new-snow-cm N] [--danger-level 1-5]` | Record an observation |
| `observation list [--kind K] [--zone Z] [--limit N]` | List observations |
| `observation trends [--as-of T] [--days N] [--zone Z]` | Per-kind counts, average temperature/danger in hundredths over recorded values, max wind, total new snow, and danger-4/5 observations; exits 1 while any high-danger observation is in the window |
| `closure add --zone Z --reason R [--starts-at T] [--ends-at T] [--note T]` | Close a zone |
| `closure list [--zone Z] [--status S]` | List closures |
| `closure lift ID` | Lift a closure; reopens the zone if it was the last |
| `closure history [--as-of T] [--zone Z]` | Closed minutes per zone and reason clipped to T, longest closure, and active closures past their planned end; exits 1 while any are overdue |

Avalanche observations require `--danger-level`. Closure reasons:
`avalanche_risk`, `weather`, `maintenance`, `incident`, `grooming`,
`competition`, `other`.

## Reports

| Command | Purpose | Exit 1 when |
|---|---|---|
| `report coverage --from T --to T` | Shifts below minimum staffing | gaps exist |
| `report certs [--within-days N] [--as-of D]` | Certifications expiring soon | any listed |
| `report expired-certs [--as-of D]` | Lapsed certifications without renewal | any listed |
| `report incidents [--from T] [--to T]` | Incident statistics | never |
| `report equipment [--within-days N] [--as-of D]` | Equipment checks due | any overdue |
| `report workload --from T --to T` | Member shift hours | never |
| `report zones` | Zone counts by status | never |
| `report briefing [--on-date D]` | Morning attention list across terrain, debrief, wellness, snowmaking, facilities, K9, lifts, ski school, ticketing, events, guest services, dining, parking, retail, tours, kids club, spa, fleet workshop, lodge, banquets, and loyalty (exit 1 when not quiet) |

## Facilities and work orders

| Command | Purpose |
|---|---|
| `facility add CODE --name N --kind K [--zone Z] [--status S] [--capacity N] [--opened-on D]` | Register a lodge, patrol hut, workshop, garage, lift station, or storage building |
| `facility list [--status S] [--kind K] [--zone Z] [--search T]` / `facility show CODE [--as-of D]` | Inspect facilities; show adds system/work/inspection counts |
| `facility status CODE STATUS [--reason T]` | Set open/restricted/closed; safety holds refuse a manual reopen |
| `facility update CODE [--name N] [--capacity N] [--zone Z \| --clear-zone] [--notes T]` | Update facility details |
| `facility system-add CODE --facility F --kind K --installed-on D --service-interval-days N [--status S]` | Register a heating, water, electrical, fire-alarm, generator, or septic system |
| `facility system-list [--facility F] [--kind K] [--status S] [--as-of D]` / `facility system-show CODE [--as-of D]` | Systems with derived last-service and next-due dates |
| `facility service-record --system S --result passed\|failed (--member M \| --contractor C) [--on-date D] [--cost-cents N]` | Record a service; a critical failure restricts the facility, a pass advances the due date |
| `facility service-overdue [--facility F] [--as-of D]` | Systems past due; exits 1 when any |
| `facility work-add CODE --facility F --title T --category C --requested-by M --due-on D [--priority P] [--assigned-member M \| --contractor C] [--opened-on D] [--estimated-cost-cents N]` | Open a work order (expired-insurance contractors refused) |
| `facility work-list [--facility F] [--status S] [--priority P] [--category C] [--contractor C] [--assigned-member M] [--as-of D]` / `facility work-show CODE [--as-of D]` | Work orders with age and cost variance |
| `facility work-advance CODE --status S [--blocked-reason T] [--actual-cost-cents N --completion-note T] [--completed-on D]` | Move an order; blocked needs a reason, done needs actual cost and a note |
| `facility work-overdue [--facility F] [--as-of D]` | Open orders past due; exits 1 when any |
| `facility work-aging [--as-of D]` | Open-work aging buckets (0-7, 8-30, 31-90, 91+ days); exits 1 when any overdue |
| `facility inspection-record CODE --facility F --inspector M --kind K --result pass\|fail --next-due-on D [--on-date D] [--findings-count N]` | Record an inspection; a failed fire inspection closes the facility until a fire pass |
| `facility inspection-list [--facility F] [--kind K] [--result R] [--from D --to D] [--as-of D]` | List inspections |
| `facility inspection-overdue [--facility F] [--as-of D]` | Latest inspection per facility+kind past next due; exits 1 when any |
| `facility contractor-add CODE --name N --trade T --insurance-expires-on D [--email E] [--phone P] [--status S]` | Register a contractor (email or phone required, both validated) |
| `facility contractor-list [--status S] [--trade T] [--search T] [--as-of D]` | Contractors with insurance days left |
| `facility contractor-expiring [--as-of D] [--within-days N]` | Active insurance expired or expiring in window; exits 1 when any |
| `facility summary [--as-of D] [--from D --to D]` | Per-facility open work by priority, overdue services/inspections, window spend; exits 1 on attention |
| `facility spend [--from D --to D] [--as-of D]` | Window spend by category and facility plus estimate variance, exact USD cents |
| `facility contractor-workload [--from D --to D] [--as-of D]` | Contractor open/blocked/overdue load and completed spend; exits 1 on overdue or uninsured open work |

Critical systems are heating, water, electrical, and fire_alarm: a
failed service on one restricts its facility (`critical_system_failure`)
until a passing service clears the last critical failure; generator
and septic failures do not restrict occupancy. A failed fire
inspection closes the facility (`failed_fire_inspection`) until a
later fire inspection passes, downgrading to restricted if a critical
system is still out. Manual restrictions are never lifted by these
recoveries. Money is exact USD cents; work-order variance is reported
in cents and basis points. Contractor insurance covers through its
expiry date and lapses the day after.

## Import, export, backup

| Command | Purpose |
|---|---|
| `export KIND [--format json\|csv] [--output FILE]` | Export `members`, `zones`, `equipment`, `certifications`, `teams`, `patients`, `courses`, `materials`, `stations`, `vehicles`, `volunteers`, `signs`, `invoices`, `alerts`, `permits`, `bulletins`, `requirements`, `assets`, `segments`, `features`, `debriefs`, `actions`, `standdowns`, `checkins`, `repairs`, `lessons`, `exposure`, `errors`, `snowguns`, `snowsources`, `snowruns`, `facilities`, `workorders`, `contractors`, `dogs`, `deployments`, `lifts`, `instructors`, `lessonproducts`, `rentalitems`, `ticketproducts`, `gates`, `events`, `venues`, `menuitems`, `lostitems`, `groups`, `lots`, `routes`, `shops`, `retailproducts`, `tourproducts`, `kidsrooms`, `kidsprogrammes`, `sparooms`, `spatreatments`, `spatherapists`, `fleetservices`, `fleetlicences`, `lodgeproperties`, `lodgeroomtypes`, `lodgerooms`, `lodgeseasons`, `banquetspaces`, `banquetpackages`, `banquetcoordinators`, `loyaltytiers`, `loyaltymembers`, `loyaltyrewards`, or `loyaltycampaigns` |
| `import KIND FILE [--format json\|csv]` | Import `members`, `zones`, `equipment`, `teams`, `courses`, `stations`, `vehicles`, `volunteers`, `requirements`, `assets`, `segments`, `features`, `checkins`, `standdowns`, `actions`, `snowguns`, `snowsources`, `facilities`, `contractors`, `dogs`, `lifts`, `instructors`, `lessonproducts`, `rentalitems`, `ticketproducts`, `gates`, `events`, `venues`, `menuitems`, `lostitems`, `groups`, `lots`, `routes`, `shops`, `retailproducts`, `tourproducts`, `kidsrooms`, `kidsprogrammes`, `sparooms`, `spatreatments`, `spatherapists`, `fleetservices`, `fleetlicences`, `lodgeproperties`, `lodgeroomtypes`, `lodgerooms`, `lodgeseasons`, `banquetspaces`, `banquetpackages`, `banquetcoordinators`, `loyaltytiers`, `loyaltymembers`, `loyaltyrewards`, or `loyaltycampaigns`; partial imports exit 1 and list failed rows |
| `backup DESTINATION [--force]` | Consistent database backup, 0600 |
| `restore SOURCE [--force]` | Validate and restore a backup |

Import records use the same field names as export. Unknown fields are
refused per row; valid rows still land. Bulletin exports are the
published record (author, reviewer, window, overall danger and label)
and are not importable, because publication is a reviewed act.
Requirement exports write weekdays as the comma list the CLI accepts,
so weekday and date-range requirements both round-trip, including
suspended status. Asset exports carry the register inputs plus
lifecycle status; only `in_service` assets import back, because
quarantine, retirement, and disposal are audited transitions that
import refuses to fabricate. The same rule covers the round-08
registers: only a `standby` lift, an `active` instructor (whose
member must exist and be active), an `active` lesson or ticket
product, and an `available` rental item import back, because
operating, maintenance, closed, rented, stood-down, and retired
states are earned through their own commands. A gate has no earned
state and imports `open` or `closed` exactly as recorded. The
round-09 registers follow the same rule: only a `draft` event, a
`closed` or `seasonal` venue (open is earned by an available menu
item), a `stored` lost item, and a `booked` group import back,
because open, full, running, claimed, returned, disposed, and
confirmed states are earned through their own commands. A menu
item has no earned state and imports available or 86'd exactly as
recorded, allergen and dietary sets as comma lists. The round-10
registers follow the same rule: only a `closed` or `seasonal` shop
(open is earned by a stocked active product), an `active` retail
product carrying zero stock (stock arrives through movements and
receipts, never through import), and an `active` tour product
(retirement is terminal) import back. A lot and a shuttle route
have no earned status and import exactly as recorded -- with no
vehicles inside, no sales at the till, and no bookings behind
them, because live work never travels with a register row. The
round-11 registers follow the same rule: only a `closed` kids
room (open is earned by ratio-satisfying carers with a lead, and
maintenance needs its stated reason), a `closed` spa room (a
pool opens on an in-range water check that day), and `active`
kids programmes, spa treatments, spa therapists, fleet service
schedules, and fleet licences import back, because retired,
leave, and revoked states are audited decisions. Contraindication
and qualification sets travel as comma lists. Fleet vehicles
keep their established `vehicles` kind; `fleetservices` and
`fleetlicences` are the workshop registers beside them, and no
enrolments, bookings, or work orders travel with any of them.
The round-12 registers follow the same rule: only an `open`
lodge property, an `active` room type, a `dirty` room (ready is
earned by inspected cleaning and occupied by check-in), a
`closed` banquet space, and `active` banquet packages and
coordinators and loyalty tiers, members, rewards, and campaigns
import back; rate seasons carry no status. Feature, inclusion,
specialty, and benefit sets travel as comma lists, and no
reservations, bookings, or loyalty points travel with them.

## Health, metrics, logging

| Command | Purpose |
|---|---|
| `health` | Integrity, foreign-key, and schema checks plus error-tracking evidence; exit 1 when degraded |
| `metrics [--format text\|prometheus]` | Table counts and open-work gauges |

Global `--log-level debug|info|warning|error` (or `RIDGEWARD_LOG_LEVEL`)
emits structured JSON log lines on stderr; the default `warning` keeps
stderr clean for the JSON error contract.

## Teams, dispatch, mutual aid

| Command | Purpose |
|---|---|
| `team add CODE --name N --kind K [--status S] [--zone Z]` | Add a response team |
| `team list [--status S] [--kind K]` / `team show CODE` / `team status CODE S` | Inspect teams |
| `team member-add TEAM MEMBER --role R [--on-date D]` | Roster a member (certification-checked) |
| `team member-remove TEAM MEMBER` | Remove a roster member |
| `dispatch assign CODE --incident I --team T [--assigned-at T]` | Dispatch a team (one open dispatch per team) |
| `dispatch list [--incident I] [--team T] [--status S]` / `dispatch show CODE` | Inspect dispatches |
| `dispatch advance CODE STATUS [--at T] [--note T]` | `assigned -> en_route -> on_scene -> returning -> completed` |
| `dispatch summary` | Dispatch and mutual-aid counts, average response minutes |
| `dispatch load [--from T] [--to T]` | Per-team load in the assigned-at window: dispatches, open/completed/cancelled, share and average response in hundredths, scene minutes, idle teams, and load spread among dispatchable teams |
| `dispatch response-times [--target-minutes N] [--from T] [--to T]` | Assigned-to-on-scene minutes by incident severity (average hundredths, lower median, nearest-rank p90, max), breaches strictly over target (default 20); exits 1 while any breach exists |
| `mutual-aid request CODE --incident I --agency A --kind K [--count N] [--needed-by T]` | Request outside help |
| `mutual-aid list [--incident I] [--status S]` / `mutual-aid advance CODE STATUS` | Track requests |

## Patients and care

| Command | Purpose |
|---|---|
| `patient add CODE --incident I --triage T [--age-band B] [--complaint T] [--allergies T]` | Add a coded patient record |
| `patient list [--incident I] [--status S] [--triage T]` / `patient show CODE` | Inspect patients with care records |
| `patient status CODE STATUS [--triage T]` | `under_care -> transported -> handed_over`, or `released`/`deceased` |
| `patient summary` | Triage/status counts and care totals |
| `patient outcomes [--from T] [--to T]` | Zero-filled triage-by-status outcome matrix for incidents reported in the half-open window, closed/handed-over shares in hundredths of a percent, handover destinations and transport modes |
| `patient follow-ups [--as-of T] [--stale-after-minutes N]` | Open patients by minutes since last assessment/treatment (or incident report when never assessed), stale at/over the threshold (default 120); exits 1 while any are stale |
| `assessment add PATIENT [--kind K] [--assessed-at T] [--assessor M] [--pulse N] [--spo2 N] ...` | Record range-checked vitals (at least one) |
| `assessment list PATIENT` | Assessment history |
| `treatment add PATIENT --kind K [--detail T] [--treated-at T] [--provider M]` | Record a treatment (medication needs `--detail`) |
| `treatment list PATIENT` | Treatment history |
| `handover add PATIENT --destination D --receiving-party P --transport-mode M` | Hand over; closes the episode |
| `handover list PATIENT` | Handover history |

## Avalanche control and materials

| Command | Purpose |
|---|---|
| `avalanche path-add CODE --zone Z --name N [--aspect A]` / `path-list` | Control paths |
| `avalanche mission-add CODE --path P --lead M --method M --planned-at T` | Plan a mission (lead needs `avalanche_level_2`) |
| `avalanche mission-list` / `mission-show CODE` | Inspect missions |
| `avalanche mission-advance CODE STATUS [--result R] [--crown-depth-cm N] [--release-width-m N] [--note T]` | Complete needs `--result`; abort needs `--note` |
| `avalanche material-add CODE --kind K --name N [--quantity N] [--low-threshold N]` | Stock item with opening balance |
| `avalanche material-list [--kind K] [--low-only]` | Stock levels; `--low-only` exits 1 when any are low |
| `avalanche material-move STOCK KIND --quantity N [--mission M]` | Ledger movement; `used` needs `--mission`; stock never goes negative |
| `avalanche material-movements STOCK` | Ledger history with balances |
| `avalanche summary` | Mission counts, releases, low stock (exit 1 when low) |
| `avalanche path-history [--path P] [--as-of D] [--stale-after-days N]` | Per-path missions, results, release rate in hundredths, max crown/width, days since last completed mission; active paths stale at/over the threshold (default 14 days) or never completed exit 1 |

## Lift evacuation

| Command | Purpose |
|---|---|
| `lift plan-add CODE --zone Z --name N --chairs N [--seats-per-chair N]` | Plan for a lift zone |
| `lift plan-list [--status S]` | List plans |
| `lift start CODE --plan P --lead M [--incident I] [--started-at T]` | Start (lead needs `lift_evacuation`) |
| `lift list [--status S]` / `lift show CODE` | Events with progress |
| `lift batch EVENT --chair N --evacuees N` | Account for one chair, exactly once |
| `lift advance CODE completed\|cancelled [--note T]` | Complete only when every chair is accounted for |
| `lift summary` | Event counts and totals |

## Lift operations

| Command | Purpose |
|---|---|
| `lift lift-add CODE --zone Z --name N --kind K --capacity-per-hour N --length-m N --vertical-m N --carriers N [--wind-limit-kmh N] [--installed-on D]` | Register a lift; lands in `standby` with its open blockers |
| `lift lift-list [--status S] [--kind K] [--zone Z] [--search T] [--as-of D]` | Register with check, inspection, and defect state |
| `lift lift-show CODE` | One lift with defects, checks, inspections, operating days |
| `lift lift-status CODE STATUS` | Manual move; `operating` is earned by `open`, left by `close`; retired is terminal |
| `lift lift-update CODE [--name N] [--capacity-per-hour N] [--carriers N] [--wind-limit-kmh N] [--notes T]` | Correct register facts; retired frozen, operating keeps its limits |
| `lift check-record --lift L --checker M --results item:pass\|fail,... [--checked-at T]` | Daily pre-operation check over all eight items; a failed critical item drops the lift to `maintenance` |
| `lift check-list [--lift L] [--result R] [--from-on D] [--to-on D]` | Check history, newest first |
| `lift check-show ID` | One check with every item result |
| `lift checks-missing [--as-of D]` | Standby/operating lifts unchecked that day; exits 1 when any |
| `lift defect-add CODE --lift L --title T --reported-by M [--severity S] [--reported-at T]` | Report a defect; `critical` forces `maintenance` and stops a running day |
| `lift defect-list [--lift L] [--status S] [--severity S] [--open-only] [--search T]` | Defects by severity; `--open-only` exits 1 when any are open |
| `lift defect-show CODE` | One defect |
| `lift defect-advance CODE STATUS [--at T] [--resolution T]` | Move a defect; resolving needs `--resolution` and frees `standby` after the last critical |
| `lift inspection-record --lift L --inspector M --kind monthly\|annual --result pass\|fail [--inspected-on D] [--at T]` | Periodic inspection; fail closes the lift until a pass |
| `lift inspection-list [--lift L] [--kind K] [--result R]` | Inspection history, newest first |
| `lift inspections-due [--as-of D]` | Overdue, failed, or never-inspected lifts; exits 1 when any |
| `lift open CODE --operator M [--at T] [--wind-kmh N]` | Open the operating day; passing check today, current inspection, no open critical defect, wind under the limit |
| `lift close CODE [--at T] [--reason T]` | Close the day back to `standby`, ending any active hold |
| `lift hold CODE --wind-kmh N --reason T [--at T]` | Start a wind hold on a running lift |
| `lift resume CODE [--at T]` | End the active wind hold |
| `lift log-list [--lift L] [--status S] [--from-on D] [--to-on D]` | Operating days with exact minutes and hold downtime |
| `lift ops-summary [--as-of D]` | Counts by status/kind plus problems; exits 1 when attention is needed |
| `lift downtime [--lift L] [--from-on D] [--to-on D]` | Per-lift downtime minutes and `availability_pct_x100`; exits 1 when any lift lost time |
| `lift wind-holds [--lift L] [--from-on D] [--to-on D]` | Per-lift hold totals and max wind; exits 1 when any hold occurred |

Lift kinds: `chairlift`, `gondola`, `tbar`, `magic_carpet`; statuses
`operating`, `standby`, `maintenance`, `closed`, `retired`. Checklist
items in walk order: `cable`, `brakes`, `grips`, `towers`,
`loading_area` (critical), then `unloading_area`, `signage`,
`communication`. Inspection next-due is exact days after the
inspection (monthly 30, annual 365). Wind is whole km/h against each
lift's own `--wind-limit-kmh`; downtime is exact hold minutes and
availability is hundredths of a percent (`9063` is 90.63%).

## Search operations

| Command | Purpose |
|---|---|
| `search op-add CODE --lead M [--incident I] [--subject T]` | Plan an operation |
| `search op-list` / `op-show CODE` / `op-advance CODE STATUS` | Track operations |
| `search area-add CODE --operation O --name N [--probability N] [--priority 1-5]` | Area; probabilities total at most 100% |
| `search area-list [--operation O] [--status S]` | List areas |
| `search area-assign AREA TEAM` | Assign a team |
| `search area-advance CODE STATUS [--coverage N] [--note T]` | Coverage never regresses; cleared means 100% |
| `search clue-add --operation O --kind K --description T [--area A] [--significance S]` | Log a clue |
| `search clue-list OPERATION [--significance S]` | Clue log |
| `search summary OPERATION` | Probability-weighted coverage |
| `search gaps OPERATION` | Remaining probability per area in hundredths of a point, worst first, unallocated probability, unassigned high-priority areas and unverified high clues; exits 1 while attention items exist on a live operation |

## Training, availability, payroll

| Command | Purpose |
|---|---|
| `training course-add CODE --title T --certification-kind K --duration-minutes N` | Add a course |
| `training course-list` / `session-add CODE --course C --starts-at T --ends-at T [--capacity N]` | Courses and sessions |
| `training session-list [--course C]` | List sessions with enrolment |
| `training attendance SESSION MEMBER [--status S] [--score N]` | Attendance; capacity and score rules apply |
| `training attendance-list [--session S] [--member M]` | Attendance history |
| `training signoff MEMBER --certification-kind K --assessor M --result pass\|fail` | Competency sign-off (no self sign-off) |
| `training eligibility [--certification-kind K] [--as-of D]` | Recent attendance + passing sign-off |
| `availability add MEMBER --kind time_off\|unavailable --starts-at T --ends-at T` | Block; stops shift assignment |
| `availability list [--member M]` / `availability remove ID` | Inspect and remove blocks |
| `payroll rate-set MEMBER --hourly-rate-cents N --effective-from D` | Set an hourly rate |
| `payroll rate-list [--member M]` | List rates |
| `payroll report --from T --to T` | Gross cents with weekly overtime; exit 1 if a rate is missing |

## Weather telemetry and snowpack

| Command | Purpose |
|---|---|
| `weather station-add CODE --name N [--zone Z] [--elevation-m N]` | Add a station |
| `weather station-list [--status S] [--zone Z]` / `station-show CODE` / `station-status CODE STATUS` | Inspect stations |
| `weather reading-add --station S [--at T] [--temperature-c N] [--wind-kph N] [--gust-kph N] [--battery-pct N] ...` | Record a reading; threshold alerts exit 1 |
| `weather reading-list [--station S]` / `reading-latest` | Readings; newest per station |
| `weather alert-list [--status S] [--severity S]` / `alert-ack ID` / `alert-resolve ID` | Alert lifecycle |
| `weather summary` | Stations, open alerts, silent stations |
| `snowpack pit-add CODE --aspect A --slope-degrees N --total-depth-cm N [--zone Z] [--observer M]` | Record a pit |
| `snowpack pit-list` / `pit-show CODE` | Pits with layers and tests |
| `snowpack layer-add --pit P --depth-top-cm N --thickness-cm N --hardness H --grain-type G` | Layers must not overlap or exceed pit depth |
| `snowpack layer-list --pit P` | Layers by depth |
| `snowpack test-add --pit P --kind K --result R [--fracture-depth-cm N]` | Stability test; propagation exits 1 |
| `snowpack test-list --pit P` / `summary --pit P` | Tests; profile coverage and weak layers |

## Grooming and fleet

| Command | Purpose |
|---|---|
| `grooming run-add CODE --zone Z --planned-start T [--vehicle V] [--operator M]` | Plan a run on a groomable zone |
| `grooming run-list` / `run-show CODE` / `run-advance CODE STATUS [--pass-count N]` | Run lifecycle; one in progress per trail |
| `grooming plan-set --zone Z --weekday D --target-time HH:MM` / `plan-list` | Weekly plans |
| `grooming summary` | Runs, passes, stale trails |
| `fleet vehicle-add CODE --name N --kind K [--odometer-km N]` | Add a vehicle |
| `fleet vehicle-list` / `vehicle-show CODE` / `vehicle-status CODE STATUS` | Inspect vehicles |
| `fleet maintenance-schedule --vehicle V --kind K [--due-on D] [--due-odometer-km N]` | Schedule by date and/or odometer |
| `fleet maintenance-complete ID --cost-cents N [--odometer-km N]` | Complete with exact cost |
| `fleet maintenance-list` / `maintenance-due [--within-days N]` | Records; due/overdue exits 1 |
| `fleet fuel-log --vehicle V --litres-tenths N --odometer-km N --cost-cents N [--engine-hours N]` | Fuel; meters only move forward |
| `fleet summary` | Fleet status, spend, due work |
| `fleet vehicle-reading CODE [--odometer-km N] [--engine-hours N]` | Exact meter readings, forward only |
| `fleet service-add CODE --vehicle V --kind K [--interval-hours N] [--interval-km N]` | Recurring service interval |
| `fleet service-list [--vehicle V] [--state S]` / `fleet service-complete CODE --cost-cents N` | Derived due state; completion advances the baseline |
| `fleet service-due [--vehicle V]` | Due soon or overdue; exits 1 when any |
| `fleet work-add CODE --vehicle V --fault F [--priority P]` | Open a work order |
| `fleet work-list` / `fleet work-show CODE` | Orders, critical first, exact totals |
| `fleet work-part-add CODE --name N --quantity N --unit-cents N` | Parts line at exact unit cents |
| `fleet work-labour-add CODE --minutes N --rate-cents-per-hour N [--member M]` | Labour line, exact minutes |
| `fleet work-close CODE --resolution R [--none-parts] [--none-labour]` | Earned closure; both sides accounted |
| `fleet fuel-report [--vehicle V] [--from-on D] [--to-on D]` | Consumption per hour and per 100 km, exact |
| `fleet inspection-add CODE --vehicle V --inspector M` | Open a daily inspection |
| `fleet inspection-item-add CODE --item I --result R [--severity S]` | One daily-check item, defect severity |
| `fleet inspection-list` / `fleet inspection-complete CODE` | Derived verdict; critical defect pulls the vehicle out |
| `fleet wear-add --vehicle V --component C --position P --remaining-tenths-mm N --limit-tenths-mm N` | Tyre/track wear measurement |
| `fleet wear-list [--latest-only] [--state S]` | Wear with ok/worn/critical state |
| `fleet licence-add CODE --member M --vehicle-kind K --licence-number N --issued-on D --expires-on D` | Operator licence |
| `fleet licence-list [--member M]` | Licences by member and kind |
| `fleet operator-assign CODE --vehicle V --member M --starts-at T --ends-at T` | Licensed operator; overlaps refused |
| `fleet operator-list [--on D]` | Assignments by vehicle, member, or day |
| `fleet availability [--kind K]` | Readiness with every hold named; exits 1 when held |
| `fleet cost-report [--vehicle V] [--from-on D] [--to-on D]` | Settled spend and open commitments, exact cents |

## Radio and billing

| Command | Purpose |
|---|---|
| `radio channel-add CODE --name N --frequency 146.520 [--purpose P]` | Add a channel; live frequencies are unique |
| `radio channel-list` / `channel-status CODE STATUS` | Channels; restricted refuses routine traffic |
| `radio log-add --channel C --from-call A --to-call B --message T [--kind K] [--incident I]` | Log traffic; emergency/medical need an incident |
| `radio log-list [--channel C] [--incident I] [--kind K]` | Traffic log |
| `radio check-add --channel C --member M --result R` / `check-list` | Member radio checks |
| `radio summary [--stale-hours N]` | Traffic by kind, stale/unreachable members |
| `billing rate-add CODE --service S --unit U --rate-cents N --effective-from D` | Add a rate card |
| `billing rate-list` / `rate-current --service S --on D` | Rate cards; rate in force |
| `billing invoice-add CODE --payer N [--incident I]` | Draft invoice |
| `billing line-add --invoice I --service S --description T [--quantity N] [--unit-rate-cents N \| --rate-card C]` | Draft-only lines, rate snapshotted |
| `billing invoice-show CODE` / `invoice-list [--overdue-only]` | Totals, balance, overdue flag |
| `billing invoice-issue CODE [--due-days N]` / `invoice-void CODE` | Issue or void (unpaid only) |
| `billing invoice-pay --invoice I --amount-cents N --method M` | Payment cannot exceed balance |
| `billing summary` | Billed/collected/outstanding cents, overdue invoices |

## Volunteers and safety

| Command | Purpose |
|---|---|
| `volunteer add CODE --name N [--orientation-on D] [--waiver-on D] [--emergency-contact T]` | Register an applicant |
| `volunteer update CODE [--orientation-on D] [--waiver-on D] [--emergency-contact T]` | Onboarding milestones |
| `volunteer status CODE STATUS` | Activation requires orientation, waiver, contact |
| `volunteer list [--status S]` | Volunteers |
| `volunteer hours-log --volunteer V --worked-on D --minutes N --activity A` | Active only; bounded per day |
| `volunteer hours-list` / `summary` | Hours, leaders, recognition tiers |
| `safety campaign-add CODE --name N --theme T --starts-on D --ends-on D` | Add a campaign |
| `safety campaign-list` / `campaign-status CODE STATUS` | Campaigns |
| `safety sign-add CODE --zone Z --kind K --message T [--campaign C] [--interval-days N]` | Install a sign |
| `safety sign-list` / `sign-show CODE` | Signs with inspections |
| `safety sign-inspect --sign S --condition C [--action A] [--inspector M]` | Inspection drives status and next due |
| `safety sign-inspections --sign S` / `sign-overdue` | History; overdue exits 1 |
| `safety summary` | Campaigns, signs, overdue and needs-repair |

## Show, status, and summary commands

Every leaf command is named in full here so this reference can be
checked mechanically against the parser.

| Command | Purpose |
|---|---|
| `avalanche path-list [--status S] [--zone Z]` | Avalanche paths |
| `avalanche mission-show CODE` | One control mission |
| `search op-show CODE` | One search operation |
| `search op-advance CODE STATUS [--at T] [--note T]` | Move a search operation |
| `training session-add CODE --course C --starts-at T --ends-at T [--location T] [--instructor M] [--capacity N]` | Schedule a session |
| `weather station-show CODE` | One weather station |
| `weather station-status CODE STATUS` | `active`, `maintenance`, or `retired` |
| `weather reading-latest` | Newest reading per station |
| `weather alert-ack ALERT_ID` | Acknowledge a threshold alert |
| `weather alert-resolve ALERT_ID` | Resolve a threshold alert |
| `snowpack pit-show CODE` | One snow pit with layers |
| `snowpack summary --pit P` | Profile summary with weak layers |
| `fleet vehicle-show CODE` | One vehicle |
| `fleet vehicle-status CODE STATUS` | `in_service`, `maintenance`, `out_of_service`, `retired` |
| `fleet maintenance-due [--within-days N]` | Maintenance due or overdue |
| `grooming run-show CODE` | One grooming run |
| `grooming run-advance CODE STATUS [--at T] [--pass-count N] [--fuel-litres-tenths N]` | Move a run; completion records passes and fuel |
| `grooming plan-list [--weekday D]` | Weekly grooming plans |
| `radio channel-status CODE STATUS` | `active`, `restricted`, or `retired` |
| `radio check-list [--member M] [--result R]` | Member radio checks |
| `billing rate-current --service S --on D` | Rate card in force on a date |
| `billing invoice-list [--status S] [--overdue-only]` | Invoices with balances |
| `billing invoice-void CODE` | Void an unpaid invoice |
| `volunteer summary` | Hours leaders and recognition tiers |
| `safety campaign-status CODE STATUS` | `planned`, `active`, `completed`, `cancelled` |
| `safety sign-show CODE` | One sign with inspections |
| `safety sign-overdue` | Signs past inspection due; exits 1 when any |

## Incident command

| Command | Purpose |
|---|---|
| `command post-add CODE --incident I --name N [--location T]` | Create a command post |
| `command post-list [--status S] [--incident I]` | Command posts |
| `command post-show CODE` | One command post |
| `command post-status CODE STATUS` | Activate (one per incident) or demobilize |
| `command role-assign --post P --role R [--member M \| --agency A]` | Assign a command role |
| `command role-relieve --post P --role R` | Relieve the active holder |
| `command role-list --post P [--include-relieved]` | Role holders |
| `command period-add --post P --starts-at T --ends-at T` | Next operational period (max 24h) |
| `command period-status --post P --number N STATUS` | Activate or close a period |
| `command period-list --post P` | Operational periods |
| `command objective-add --post P --period N --text T [--priority P]` | Add an objective |
| `command objective-status ID STATUS` | Mark `met` or `dropped` |
| `command objective-list --post P --period N [--status S]` | Objectives; open exits 1 |
| `command order-add CODE --post P --kind K --description T [--quantity N]` | Request a resource |
| `command order-advance CODE STATUS` | Approve, order, fill, or cancel |
| `command order-list [--post P] [--status S] [--kind K]` | Orders; open exits 1 |
| `command summary` | Posts, open orders, open objectives |

## Helicopter operations

| Command | Purpose |
|---|---|
| `heli lz-add CODE --name N [--zone Z] [--surface S] [--max-weight-kg N]` | Add a landing zone |
| `heli lz-list [--status S]` | Landing zones |
| `heli lz-show CODE` | One landing zone |
| `heli lz-status CODE STATUS` | `active`, `restricted`, or `closed` |
| `heli flight-add CODE --kind K [--incident I] [--pickup-lz L] [--dropoff-lz L]` | Request a flight with recorded weather |
| `heli flight-list [--status S] [--kind K]` | Flights; open exits 1 |
| `heli flight-show CODE` | One flight request |
| `heli flight-advance CODE STATUS [--reason T]` | Approve (weather minima), launch, complete, decline (reason required) |
| `heli leg-add --flight F --kind K [--load-kg N]` | Record a hoist/short-haul/landing leg |
| `heli leg-close --flight F [--ended-at T]` | Close the open leg |
| `heli leg-list --flight F` | Flight legs |
| `heli summary` | Flights, legs and loads, landing zones |

## Backcountry permits

| Command | Purpose |
|---|---|
| `permit trailhead-add CODE --name N [--zone Z] [--capacity-parties N]` | Add a trailhead register |
| `permit trailhead-list [--status S]` | Trailheads |
| `permit trailhead-show CODE` | One trailhead |
| `permit trailhead-status CODE STATUS` | `open`, `restricted`, or `closed` |
| `permit issue CODE --trailhead T --leader N --contact C --party-size N --route R` | Issue a permit (capacity enforced) |
| `permit list [--status S] [--trailhead T]` | Permits |
| `permit show CODE` | One permit |
| `permit advance CODE STATUS [--members-returned N]` | Activate, return (all accounted), or cancel |
| `permit partial-return CODE --members-returned N` | Some members back; exits 1 |
| `permit overdue` | Parties past expected return; exits 1 when any |
| `permit mark-overdue` | Sweep active parties into overdue |
| `permit summary` | Permits, people, overdue, unaccounted members |

## Avalanche forecast

A bulletin moves `draft` -> `in_review` -> `published`, then to
`expired` or `superseded`; it can be withdrawn only before
publication. Publishing is gated: the region must be active, the
reviewer must be an active member other than the author, at least
one elevation band must carry a danger rating (1-5), the bulletin
must name an avalanche problem or carry an explicit no-problem
statement, and at least one evidence entry must be cited from the
48 hours before the window through its end. Two published bulletins
for one region may not overlap; use `forecast supersede` so the
replacement links to the bulletin it retires. Content is frozen
once published. `forecast add --from CODE` clones ratings and
problems forward for the next bulletin but never evidence, which
must be cited fresh. Reports accept `--at` to answer for a past or
future moment; a region with no live bulletin is stale and exits 1.

| Command | Purpose |
|---|---|
| `forecast region-add CODE --name N [--zone Z]` | Add a forecast region |
| `forecast region-list [--status S]` | Forecast regions |
| `forecast region-status CODE STATUS` | `active` or `suspended` (suspended cannot publish) |
| `forecast add CODE --region R --author M --valid-from T --valid-until T [--headline H] [--summary S] [--no-problem T] [--from CODE]` | Draft a bulletin (window at most 72h); `--from` clones ratings/problems, never evidence |
| `forecast list [--region R] [--status S]` | Bulletins, newest window first; also the per-region history |
| `forecast show CODE` | One bulletin with ratings, problems, and evidence |
| `forecast update CODE [--headline H] [--summary S] [--no-problem T] [--valid-from T] [--valid-until T] [--author M]` | Edit a draft or in-review bulletin |
| `forecast advance CODE STATUS` | Submit, send back, withdraw, or expire |
| `forecast publish CODE --reviewer M` | Publish after independent review and content gates |
| `forecast supersede CODE --with NEW --reviewer M` | Publish a replacement and retire the old bulletin |
| `forecast rating-set CODE --band B --level N [--trend T] [--rationale T]` | Rate danger 1-5 for one elevation band |
| `forecast problem-add CODE --type T --aspects A --elevation-min-m N --elevation-max-m N --likelihood L --size N --advice T` | Name an avalanche problem |
| `forecast problem-remove CODE PROBLEM_ID` | Remove a named problem before publication |
| `forecast evidence-add CODE --kind K --summary S --observed-at T [--source T]` | Cite snowpack or weather evidence |
| `forecast current --region R [--at T] [--public]` | Live bulletin or public summary; exits 1 when stale |
| `forecast matrix [--at T]` | Region by elevation-band danger matrix |
| `forecast problem-summary [--at T]` | Problem mix across live bulletins |
| `forecast stale [--at T]` | Active regions with no live bulletin plus 72h coverage; exits 1 when any |
| `forecast diff OLD NEW` | Danger, problem, and wording changes between bulletins |
| `forecast expire [--at T]` | Sweep published bulletins past validity to expired; exits 1 when any |
| `forecast problem-trends [--at T] [--days N] [--region R]` | Published-bulletin problem mix over the window ending at T (default 30 days), split at the midpoint with per-type delta, rising/falling types, and likelihood mix; drafts never count |
| `forecast danger-trends [--at T] [--days N] [--region R]` | Per-band rating count, average level in hundredths, max, considerable-or-worse count, rising/falling counts, half averages, and earliest/latest/peak overall danger |
## Patrol scheduling

| Command | Purpose |
|---|---|
| `schedule requirement-add CODE --zone Z --role R [--min-count N] [--weekdays mon,wed] [--starts-on D --ends-on D] [--start-time HH:MM] [--end-time HH:MM] [--priority P]` | Declare coverage a zone needs |
| `schedule requirement-list [--zone Z] [--role R] [--status S] [--priority P]` | List coverage requirements |
| `schedule requirement-show CODE` | One coverage requirement |
| `schedule requirement-status CODE STATUS` | `active` or `suspended` |
| `schedule availability-add --member M --date D --kind K [--start-time HH:MM] [--end-time HH:MM]` | Declare availability; overlapping declarations are refused |
| `schedule availability-list [--member M] [--date D] [--kind K]` | List availability declarations |
| `schedule availability-remove ID` | Remove one declaration |
| `schedule rest-set [--role R] [--min-rest-hours N] [--max-consecutive-days N] [--max-hours-7d N]` | Set rest limits for a role or globally |
| `schedule rest-list` | Effective rest rules per role |
| `schedule plan-generate CODE --starts-on D [--ends-on D]` | Generate a draft plan (up to 14 days); exits 1 when seats are unfilled |
| `schedule plan-list [--status S]` | List schedule plans |
| `schedule plan-show CODE` | Plan seats; exits 1 when any seat is unfilled |
| `schedule plan-approve CODE [--force]` | Approve into real shifts; `--force` overrides unfilled high/critical seats |
| `schedule plan-discard CODE` | Discard a draft plan |
| `schedule plan-explain CODE --requirement R --date D` | Why each candidate was picked or rejected for a seat |
| `schedule plan-fairness CODE` | Planned hours per member and the spread |
| `schedule plan-coverage CODE` | Filled versus required by zone and role; exits 1 on gaps |
| `schedule plan-gaps CODE` | Unfilled seats with rejection counts; exits 1 when any |

Requirement roles are `lead`, `patroller`, `medic`, and `dispatcher`;
priorities are `low`, `normal`, `high`, and `critical`. A requirement
names either weekdays or an inclusive date range, never both.
Availability kinds are `available`, `unavailable`, and `preferred`:
`unavailable` always wins, a windowed declaration covers only its
window, and no declaration means ordinarily available. The planner
fills seats in date, priority, start-time, zone, requirement, seat
order, preferring `preferred` members, then fewest planned minutes,
then fewest rostered minutes in the window, then member code.
Candidates are rejected as `unavailable`, `no_cert`, `overlap`,
`rest`, or `max_hours`, and every seat stores its full explanation.
Approval creates one shift per requirement and date through the shift
rules, so a member blocked since generation fails the whole approval
and the plan stays a draft.
## Equipment lifecycle

| Command | Purpose |
|---|---|
| `asset add CODE --name N --manufacturer M --serial-number S --acquired-on D --purchase-cost-cents C --useful-life-months N [--kind K] [--model M] [--salvage-cents C] [--method M] [--warranty-months N] [--equipment E] [--zone Z]` | Register a capital asset (kind from linked equipment when omitted) |
| `asset list [--status S] [--kind K] [--zone Z] [--fully-depreciated] [--as-of D] [--search T]` | Assets with book values as of a date |
| `asset show CODE [--as-of D]` | One asset with valuation, open recalls, warranty claims |
| `asset schedule CODE` | Monthly depreciation schedule, exact cents |
| `asset portfolio [--as-of D]` | Value by status and kind; exits 1 while any asset is quarantined |
| `asset retire CODE --reason T [--retired-on D]` | Retire an asset (blocked under an open recall) |
| `asset dispose CODE --proceeds-cents C [--disposed-on D]` | Dispose of a retired asset; gain/loss vs book value |
| `asset return CODE` | Return a cleared quarantined asset to service |
| `asset order-add CODE --vendor V [--ordered-on D] [--expected-on D]` | Draft a purchase order |
| `asset order-line --order O --description T --kind K --quantity N --unit-cost-cents C` | Add a priced line to a draft order |
| `asset order-advance CODE STATUS [--on D]` | Send or cancel an order (receiving states are derived) |
| `asset order-receive --order O --line N --quantity N [--received-on D] [--serials S1,S2] [--asset-prefix P] [--manufacturer M] [--model M] [--zone Z] [--salvage-cents C] [--useful-life-months N] [--method M] [--warranty-months N]` | Receive units; serials register one asset each |
| `asset order-show CODE` | One purchase order with lines and exact-cent totals |
| `asset order-list [--status S] [--vendor V] [--overdue-only]` | List purchase orders; overdue-only exits 1 when any are late |
| `asset recall-add CODE --manufacturer M --severity S [--model M] [--serial-prefix P] [--serial-from A --serial-to B] [--issued-on D]` | Issue a recall; matched assets are quarantined, exits 1 when any are |
| `asset recall-list [--status S] [--severity S]` | List recall notices with affected counts |
| `asset recall-affected [CODE]` | Assets caught by recalls; exits 1 while any is quarantined |
| `asset recall-clear CODE --note T [--asset A] [--cleared-on D]` | Clear one asset or all, with an inspection note |
| `asset warranty-file CODE --asset A --description T [--claimed-on D] [--cost-covered-cents C]` | File a claim inside the warranty window |
| `asset warranty-advance CODE STATUS [--note T] [--on D] [--cost-covered-cents C]` | Approve, deny, or resolve a warranty claim |

Asset statuses: `in_service`, `quarantined`, `retired`, `disposed`.
Depreciation methods: `straight_line`, `declining_balance`; schedules
sum exactly to cost minus salvage and book value never falls below
salvage. Purchase order statuses: `draft`, `sent`,
`partially_received`, `received`, `cancelled`. Recall severities:
`low`, `medium`, `high`, `critical`. Warranty statuses: `filed`,
`approved`, `denied`, `resolved`.

## Boundary and terrain park

| Command | Purpose |
|---|---|
| `terrain segment-add CODE --zone Z --name N --kind K --length-m N [--check-interval-days N] [--installed-on D]` | Register a boundary segment; first check due one interval after installation |
| `terrain segment-list [--status S] [--kind K] [--zone Z] [--overdue-only] [--as-of D] [--search T]` | Segments with check due state; overdue-only exits 1 when any are late |
| `terrain segment-show CODE [--as-of D]` | One segment with its checks and repairs |
| `terrain segment-status CODE STATUS` | Close a segment, or reopen it into `needs_repair` (only a passing check earns `ok`) |
| `terrain check-record --segment S --member M --result pass\|fail [--checked-at T] [--condition-notes T]` | Record a check; fail drops the segment to `needs_repair`, pass restores `ok` unless an open critical repair holds it |
| `terrain check-list SEGMENT` | Check history for one segment |
| `terrain checks-overdue [--as-of D]` | Segments past their check due date; exits 1 when any |
| `terrain repair-add CODE --segment S --title T [--assigned M] [--priority P] [--opened-on D] [--due-on D]` | Raise a repair task against a segment |
| `terrain repair-list [--status S] [--priority P] [--segment S] [--assigned M] [--overdue-only] [--as-of D] [--search T]` | Repair tasks by priority then due date; overdue-only exits 1 when any are late |
| `terrain repair-advance CODE STATUS [--on D]` | Move a repair; `done` requires a passing check on or after the day it opened |
| `terrain feature-add CODE --zone Z --name N --kind K --size-m N [--difficulty D] [--built-on D]` | Register a terrain-park feature (zone kind must be `terrain_park`) |
| `terrain feature-list [--status S] [--kind K] [--difficulty D] [--zone Z] [--overdue-only] [--as-of D] [--search T]` | Features with inspection due state; overdue-only exits 1 when any are late |
| `terrain feature-show CODE [--as-of D]` | One feature with its inspections and closures |
| `terrain feature-status CODE STATUS` | Move a feature; `retired` is terminal and maintenance never reopens directly |
| `terrain inspection-record --feature F --member M --result pass\|fail [--inspected-at T] [--landing-condition C]` | Record an inspection; fail closes the feature, pass reopens it unless a closure blocks |
| `terrain inspection-list FEATURE` | Inspection history for one feature |
| `terrain inspections-due [--as-of D]` | Features past their kind's inspection interval; exits 1 when any |
| `terrain closure-add CODE --feature F --starts-on D --ends-on D --reason T` | Schedule a maintenance closure; overlaps are refused |
| `terrain closure-list [--status S] [--feature F] [--search T]` | Maintenance closures |
| `terrain closure-advance CODE STATUS` | Activate (feature to maintenance), complete, or cancel (feature to closed pending inspection) |
| `terrain summary [--as-of D]` | Segment/feature counts by status and kind, overdue totals |
| `terrain readiness [--as-of D]` | Per-zone segments ok/total, features open/total, blocking issues; exits 1 when an open zone has a `needs_repair` segment or overdue check |
| `terrain segment-update CODE [--name N] [--length-m N] [--check-interval-days N] [--notes T]` | Correct segment facts; a new interval re-derives the due date from the last check |
| `terrain feature-update CODE [--name N] [--size-m N] [--difficulty D] [--notes T]` | Correct feature facts; retired features are frozen |
| `terrain repair-show CODE` | One repair task |
| `terrain repair-assign CODE --assigned M` | Hand an open repair to an active member |
| `terrain closure-show CODE` | One maintenance closure |
| `terrain closure-sync [--on D]` | Activate closures whose window started, complete those whose window ended |
| `terrain sweep [--as-of D]` | Morning work list: open critical repairs, then overdue checks, inspections, repairs; exits 1 when any |
| `terrain workload [--as-of D] [--days N]` | Checks, inspections, and open assigned repairs per active member, busiest first |
| `terrain closure-history [--as-of D]` | Per-feature maintenance closures in exact inclusive days (cancelled closures add no days), longest closure, next scheduled closure, and active closures past their window; exits 1 while any are overdue |

Segment kinds: `rope_line`, `fence`, `signage`, `gate`, `netting`.
Segment statuses: `ok`, `needs_repair`, `closed`; a closed segment
cannot be checked and is never overdue. Repair priorities: `low`,
`normal`, `high`, `critical`; statuses `open`, `in_progress`, `done`,
`cancelled`. Feature kinds: `jump`, `rail`, `box`, `halfpipe`,
`quarterpipe`, `wallride`, inspected every 1, 7, 7, 1, 2, and 3 days
respectively; difficulties `small`, `medium`, `large`, `extra_large`;
statuses `open`, `closed`, `maintenance`, `retired`. Landing
conditions: `good`, `firm`, `icy`, `rutted`, `thin`, `damaged`.
Closure statuses: `scheduled`, `active`, `completed`, `cancelled`.
Checkers, inspectors, and assignees must be active members.
## Incident debriefs and lessons learned

| Command | Purpose |
|---|---|
| `debrief add CODE --incident I --facilitator M --scheduled-at T` | Schedule a debrief of a resolved/cancelled incident; facilitator must be active and not the incident lead; one non-cancelled debrief per incident |
| `debrief list [--status S] [--incident I] [--facilitator M] [--overdue-only] [--as-of D]` | Debriefs with attendance/lesson/action counts; overdue-only exits 1 while a scheduled debrief is past its day |
| `debrief show CODE` | One debrief with attendees, lessons, and actions |
| `debrief hold CODE [--held-at T] [--summary T]` | Mark a scheduled debrief held |
| `debrief close CODE [--summary T] [--no-lessons T]` | Close a held debrief; gate needs summary, quorum of 2 attended including the facilitator, and a lesson or an explicit no-lessons statement; blockers are named in the error |
| `debrief cancel CODE --reason T` | Cancel a scheduled debrief (held debriefs cannot cancel) |
| `debrief attendee-add --debrief D --member M --role R [--attended]` | Seat an attendee while scheduled/held; duplicates refused |
| `debrief attendee-list --debrief D` | Attendees with roles and attendance |
| `debrief attendee-mark --debrief D --member M --attended\|--no-attended` | Mark attendance while scheduled/held |
| `debrief lesson-add --debrief D --category C --severity S --text T --recorded-by M` | Record a lesson; only while the debrief is held |
| `debrief lesson-list [--debrief D] [--category C] [--severity S] [--incident-severity S] [--search T]` | Lessons across debriefs, with incident context |
| `debrief lesson-summary [--debrief D]` | Lesson counts by category and severity, zero-filled |
| `debrief action-add CODE --debrief D --title T --owner M --due-on D [--priority P] [--lesson-id N]` | Owned, dated follow-up action once the debrief has been held; owner must be active; a linked lesson must belong to the debrief |
| `debrief action-list [--status S] [--owner M] [--debrief D] [--priority P] [--overdue-only] [--as-of D]` | Actions with overdue/blocked flags and latest verdict; overdue-only exits 1 |
| `debrief action-advance CODE STATUS [--evidence T] [--reason T] [--completed-on D]` | Move an action; done requires evidence, dropped requires a reason |
| `debrief action-overdue [--as-of D]` | Overdue actions with aging buckets (0-7, 8-30, 31+ days) plus blocked actions; exits 1 while any are overdue or blocked |
| `debrief owner-workload [--as-of D]` | Open/in-progress/overdue/done action counts per owner |
| `debrief review-add --action A --reviewer M --verdict V [--note T] [--reviewed-at T]` | Independent progress review; reviewer must not be the owner |
| `debrief review-list --action A` | Review history of one action, oldest first |
| `debrief stale [--as-of D]` | Open actions due within 7 days or overdue with no review in 14 days; exits 1 while any are stale |
| `debrief summary [--as-of D]` | Programme summary: debriefs/lessons/actions by status, category, severity, overdue counts |
| `debrief coverage [--from-on D] [--to-on D]` | Resolved incidents in the window without a closed debrief; exits 1 while any are missing (default window: last 90 days) |
| `debrief facilitator-load` | Scheduled/held/closed/cancelled debriefs per facilitator |
| `debrief action-ageing [--as-of D]` | Open actions by priority and overdue bucket (not due, 1-7, 8-30, 31-90, 91+ days), median/oldest overdue, and on-time completion share in hundredths; exits 1 while a high/critical action is overdue |
| `debrief lesson-linkage` | Lessons linked to follow-up actions by category/severity, linked share in hundredths, repeat categories across debriefs, and unlinked major/critical lessons; exits 1 while any exist |

Debrief statuses: `scheduled`, `held`, `closed`, `cancelled`.
Attendee roles: `lead`, `medic`, `dispatcher`, `observer`,
`agency_rep`. Lesson categories: `communication`, `equipment`,
`medical`, `terrain`, `staffing`, `procedure`, `other`; severities
`info`, `minor`, `major`, `critical`. Action priorities: `low`,
`normal`, `high`, `critical`; statuses `open`, `in_progress`,
`done`, `dropped`. Review verdicts: `on_track`, `at_risk`,
`blocked`; a blocked latest verdict flags the action at risk until a
newer review replaces it.
## Wellness and fatigue

| Command | Purpose |
|---|---|
| `wellness checkin --member M --sleep-minutes N --fatigue N --soreness N [--on-date D] [--illness] [--notes T]` | Submit a daily check-in; resubmitting member+date updates it (`action` says which) |
| `wellness checkin-list [--member M] [--on-date D] [--from D --to D] [--illness-only] [--min-fatigue N]` | List check-ins (today by default) |
| `wellness checkin-show MEMBER [--on-date D]` | One member's check-in for a date |
| `wellness checkin-history MEMBER [--from D --to D]` | A member's check-ins over a window (28 days by default) |
| `wellness checkin-trends MEMBER [--from D --to D]` | Exact averages (hundredths), coverage, illness/high-fatigue/low-sleep day counts |
| `wellness checkin-missing [--on-date D]` | Rostered members with no check-in that date; exits 1 when any |
| `wellness exposure-add --member M --kind K --started-at T --ended-at T [--zone Z] [--altitude-m N] [--temperature-c-x10 N]` | Log field exposure (max 16h, overlaps refused, temperature in exact tenths) |
| `wellness exposure-list [--member M] [--zone Z] [--kind K] [--from D --to D] [--min-minutes N]` | List exposure logs with exact minutes |
| `wellness exposure-totals [--member M] [--from D --to D]` | Exposure minutes per member and kind, clipped to the window |
| `wellness exposure-zones [--from D --to D]` | Exposure minutes, logs, and members per zone |
| `wellness flags [--on-date D] [--max-hours-7d N]` | Fatigue flags with reasons; exits 1 when anyone is flagged |
| `wellness compliance [--on-date D] [--member M] [--violations-only]` | Rest compliance vs rest rules, exact minutes; exits 1 on violations |
| `wellness readiness [--on-date D]` | Team green/amber/red counts and members; exits 1 when any red |
| `wellness readiness-show MEMBER [--on-date D]` | One member's readiness, compliance, latest check-in; exits 1 when red |
| `wellness standdown-add CODE --member M --ordered-by L --starts-on D --ends-on D --reason R` | Order a stand-down (lead only; overlapping active orders refused) |
| `wellness standdown-list [--member M] [--status S] [--reason R] [--as-of D]` | List stand-down orders with derived status |
| `wellness standdown-show CODE [--as-of D]` | One stand-down order |
| `wellness standdown-clear CODE --cleared-by L [--cleared-on D]` | Clear a stand-down (lead only, never the member themselves) |
| `wellness standdown-active [--on-date D]` | Stand-downs covering a date; exits 1 when any |
| `wellness summary [--on-date D] [--from D --to D]` | Coverage, flags, stand-downs, exposure by kind, violations; exits 1 on problems |
| `wellness sleep-debt [--on-date D] [--days N] [--target-minutes N] [--flag-debt-minutes N]` | Cumulative sleep debt per active member over the window (missing check-ins counted as missing days, never assumed sleep), worst first; exits 1 while anyone reaches the flag debt (default 600 minutes) |

Exposure kinds: `patrol`, `rescue`, `training`, `avalanche_control`,
`lift_ops`. Stand-down reasons: `fatigue`, `illness`, `injury`,
`personal`, `other`; statuses `active`, `cleared`, and `expired`
(derived from the end date, never stored). Duty for rest accounting is
assigned/confirmed/completed shift assignments plus exposure, merged
so overlaps count once, measured in exact minutes against the
member's rest rule. An active stand-down blocks shift assignment for
shift dates inside its range (`member_stood_down`).

## Snowmaking

| Command | Purpose |
|---|---|
| `snowmaking gun-add CODE --zone Z --name N --kind K --rated-flow-lpm N [--installed-on D]` | Register a snow gun in a zone |
| `snowmaking gun-list [--status S] [--kind K] [--zone Z] [--search T]` | Guns with season production totals |
| `snowmaking gun-show CODE` | One gun with its runs and service tasks |
| `snowmaking gun-status CODE STATUS` | Move to maintenance, ready, or retired; `running` is earned by a started run and retired is terminal |
| `snowmaking gun-update CODE [--name N] [--rated-flow-lpm N] [--notes T]` | Correct gun facts; retired guns are frozen |
| `snowmaking source-add CODE --name N --capacity-litres N --level-litres N [--refill-lpm N] [--low-level-pct N]` | Register a water source |
| `snowmaking source-list [--low-only] [--search T]` | Sources with level percent and headroom; low-only exits 1 when any are low |
| `snowmaking source-show CODE` | One source with its adjustment history |
| `snowmaking source-adjust CODE --kind draw\|refill --litres N --reason T [--at T]` | Audited level change; never past empty or capacity |
| `snowmaking window-add CODE --starts-at T --ends-at T --wet-bulb-c-x10 N --wind-kmh N` | Record a forecast weather window |
| `snowmaking window-list [--verdict V] [--from-on D] [--to-on D]` | Windows with derived suitability verdicts |
| `snowmaking window-report [--as-of D]` | Upcoming verdict counts and next suitable window; exits 1 when none is suitable |
| `snowmaking service-add CODE --gun G --title T --due-on D [--priority P] [--assigned M] [--opened-on D]` | Raise a service task; critical drops a ready gun to `maintenance` |
| `snowmaking service-list [--status S] [--priority P] [--gun G] [--assigned M] [--overdue-only] [--as-of D] [--search T]` | Tasks by priority then due date; overdue-only exits 1 when any are late |
| `snowmaking service-advance CODE STATUS [--on D]` | Move a task; closing the last open critical returns the gun to `ready` |
| `snowmaking service-overdue [--as-of D]` | Overdue service tasks; exits 1 when any |
| `snowmaking production [--by zone\|gun\|day] [--from-on D] [--to-on D]` | Completed runs, minutes, water, energy, depth, and efficiency per group |
| `snowmaking season [--from-on D] [--to-on D]` | Season totals, guns/sources/zones used, wet-bulb average, per-kind breakdown |
| `snowmaking utilization --from-on D --to-on D` | Per-gun completed minutes as tenths of a percent of the period |
| `snowmaking summary [--as-of D]` | Gun/run counts, low sources, overdue service; exits 1 when attention is needed |
| `snowmaking run-plan CODE --gun G --source S --operator M --starts-at T --ends-at T [--window W] [--planned-water-litres N]` | Plan a run; overlaps per gun and unsuitable windows are refused |
| `snowmaking run-start CODE [--at T]` | Start a planned run; the gun goes `running` |
| `snowmaking run-complete CODE --ended-at T --wet-bulb-c-x10 N --water-litres N --energy-kwh-x10 N --snow-depth-cm N` | Complete a started run; draws water, stops the gun |
| `snowmaking run-cancel CODE` | Cancel a planned or started run without drawing water |
| `snowmaking run-record CODE --gun G --source S --operator M --started-at T --ended-at T --wet-bulb-c-x10 N --water-litres N --energy-kwh-x10 N --snow-depth-cm N` | Record a completed run after the fact |
| `snowmaking run-list [--gun G] [--source S] [--operator M] [--window W] [--status S] [--from-on D] [--to-on D]` | Runs with derived flow and efficiency |
| `snowmaking run-show CODE` | One production run |

Gun kinds: `fan`, `lance`, `tower`; statuses `ready`, `running`,
`maintenance`, `retired`. Wet-bulb temperature is exact tenths of a
degree Celsius (`--wet-bulb-c-x10 -45` is -4.5 C) and energy is
tenths of a kilowatt-hour. A window is `suitable` at -3.0 C or
colder with wind at most 30 km/h, `marginal` while it still freezes
(-2.0 C or colder, wind at most 50 km/h), otherwise `unsuitable`.
A source is low at or below its `--low-level-pct` of capacity
(default 20).

Run statuses: `planned`, `started`, `completed`, `cancelled`. A run
lasts at most 24 hours, no two planned/started/completed runs for
one gun overlap, the operator must be an active member, and the wet
bulb must be -2.0 C or colder (`--wet-bulb-c-x10` at most -20) or
the run is refused. Completing or recording a run draws its water
from the source (refused when the source holds less) and returns a
running gun to `ready`. Derived rates are exact integers:
`flow_lpm_x10` tenths of a litre per minute, `kwh_per_m3_x100`
hundredths of a kWh per cubic metre of water, `rated_flow_pct_x10`
tenths of a percent of the gun's rated flow (flow above 150 percent
of rated is refused as a meter error).

Service priorities: `low`, `normal`, `high`, `critical`; statuses
`open`, `in_progress`, `done`, `cancelled`. An open critical task
holds its gun in `maintenance` until it closes.
## Avalanche rescue dogs (K9)

| Command | Purpose |
|---|---|
| `k9 dog-add CODE --name N --breed B --born-on D --sex S --handler M [--status S] [--notes T]` | Register a dog to an active handler; operational at registration is refused (no certification yet) |
| `k9 dog-list [--status S] [--handler M] [--search T] [--as-of D]` | Dogs with handler, record counts, latest weight, and derived age |
| `k9 dog-show CODE [--as-of D]` | One dog with certifications, vet visits, weights, deployments, and training |
| `k9 dog-status CODE STATUS [--on-date D]` | Move training/operational/rest/retired; operational requires a valid avalanche-search certification that day; retired is terminal |
| `k9 dog-update CODE [--name N] [--breed B] [--handler M] [--notes T]` | Update a dog; handler changes are audited with from/to |
| `k9 cert-add --dog D --kind K --issued-on D --expires-on D --assessor M [--notes T]` | Record a certification; assessor must be active and not the handler; same-kind windows may not overlap |
| `k9 cert-list [--dog D] [--kind K] [--as-of D]` | Certifications with derived upcoming/valid/expired state and days to expiry |
| `k9 cert-expiring [--as-of D] [--within-days N]` | Latest certification per dog+kind expired or expiring within the window (default 30); exits 1 when any |
| `k9 training-add --dog D --handler M --on-date D --kind K --duration-minutes N --result R [--notes T]` | Log a training session (retired dogs refused) |
| `k9 training-list [--dog D] [--handler M] [--kind K] [--from-on D] [--to-on D]` | Training sessions in a window |
| `k9 training-weekly [--as-of D] [--week-start D] [--target-minutes N]` | ISO-week minutes per non-retired dog vs target (default 180), deficit named; exits 1 when any below |
| `k9 deploy-add CODE --dog D --incident I --deployed-at T [--handler M] [--substitute-reason T] [--returned-at T --outcome O] [--area-searched-m2 N] [--notes T]` | Deploy an operational, certified, injury-free dog to an open incident; substitute handlers need a reason; overlaps refused |
| `k9 deploy-close CODE --returned-at T --outcome O [--area-searched-m2 N]` | Record an open deployment's return; find/no_find require searched area |
| `k9 deploy-list [--dog D] [--incident I] [--handler M] [--outcome O] [--open-only]` | Deployments with substitute flag, open state, and exact duration minutes |
| `k9 deploy-show CODE` | One deployment with substitute flag, open state, and exact duration |
| `k9 deploy-stats [--from-on D] [--to-on D]` | Outcome counts (zero-filled), exact deployment minutes and hours x100, total area searched |
| `k9 vet-add --dog D --on-date D --kind K --vet-name N [--next-due-on D] [--cleared] [--notes T]` | Record a vet visit; `--cleared` on a checkup ends an injury block |
| `k9 vet-list [--dog D] [--kind K]` | Vet visits with effective due date (explicit, or visit + 365 days) |
| `k9 vet-overdue [--as-of D]` | Non-retired dogs past due or never seen, worst first; exits 1 when any |
| `k9 weight-add --dog D --on-date D --kg-x10 N [--notes T]` | Log weight in exact tenths of a kilogram, with change from the previous log |
| `k9 weight-list DOG` | Weight history oldest first, each with exact change from the previous log |
| `k9 readiness [--at T] [--rest-hours N] [--target-minutes N] [--dog D]` | Per-dog readiness with named blockers; exits 1 when an operational dog is unready |
| `k9 summary [--as-of D]` | Team counts, ready dogs, expiring certifications, overdue vet care, deployment and training totals; exits 1 while problems remain |
| `k9 handler-workload [--as-of D] [--days N]` | Dogs carried, deployments, deployment minutes, and training per handler over a trailing window, busiest first |

Dog statuses: `training`, `operational`, `rest`, `retired`
(terminal). Certification kinds: `avalanche_search` (gates
operational status and deployment), `tracking`, `obedience`,
`first_aid_k9`. Training kinds: `search`, `obedience`, `agility`,
`scent`; results `pass`, `fail`, `partial`. Deployment outcomes:
`find`, `no_find`, `stood_down`; dogs deploy only to incidents in
`reported`, `dispatched`, `on_scene`, or `transporting`. Vet kinds:
`checkup`, `vaccination`, `injury`; an injury blocks deployment
until a later visit is recorded `--cleared`. Readiness blockers:
`not_operational`, `certification_invalid`, `injury_blocked`,
`vet_never_seen`, `vet_overdue`, `training_below_target`,
`currently_deployed`, `rest_insufficient` (default rest 12 hours
after returning).

## Ticketing and passes

| Command | Purpose |
|---|---|
| `ticket product-add CODE --name N --kind K --price-cents N [--age-band B] [--validity-days N] [--points N] [--min-age N] [--max-age N] [--zone Z] [--refund-cutoff-on D] [--notes T]` | Register a pass product; zone scope is every zone unless `--zone` names one |
| `ticket product-list [--status S] [--kind K] [--age-band B] [--zone Z] [--search T]` | Products with passes sold, active passes, blackout count, and paid/refund totals |
| `ticket product-show CODE` | One product with its blackout dates |
| `ticket product-update CODE [--name N] [--price-cents N] [--status S] [--notes T]` | Correct a product or retire/reactivate it; sold passes keep their terms |
| `ticket blackout-add --product P --blackout-on D --reason R [--notes T]` | Black out one date for a product |
| `ticket blackout-list [--product P] [--from-on D] [--to-on D]` | Blackout dates by product and range |
| `ticket blackout-remove --product P --blackout-on D` | Lift one blackout date |
| `ticket gate-add CODE --zone Z --name N [--points-cost N] [--duplicate-window-minutes N] [--status S] [--notes T]` | Register an entry gate in a zone |
| `ticket gate-list [--status S] [--zone Z] [--search T]` | Gates with scan totals and points deducted |
| `ticket gate-update CODE [--name N] [--points-cost N] [--duplicate-window-minutes N] [--status S] [--notes T]` | Correct a gate, reprice its points cost, or open/close it |
| `ticket sell CODE --product P --holder N --birth-date D [--channel C] [--sold-on D] [--valid-from D] [--discount-pct N] [--commission-pct N] [--partner N] [--notes T]` | Sell a pass to a named holder; the age band is checked at sale |
| `ticket pass-list [--status S] [--product P] [--kind K] [--age-band B] [--channel C] [--search T]` | Passes with validity, points balance, and scan totals |
| `ticket pass-show CODE` | One pass with its sale and scan history |
| `ticket pass-status CODE STATUS [--on D]` | Suspend, report lost, or reinstate a pass |
| `ticket pass-expire [--as-of D]` | Expire active passes past validity; exits 1 when any expire |
| `ticket sale-list [--channel C] [--product P] [--from-on D] [--to-on D] [--search T]` | Sales with exact-cent discount, commission, and refund amounts |
| `ticket sale-show CODE` | The sale behind one pass |
| `ticket refund CODE --on D --reason R` | Refund a pass pro-rata by unused days or remaining points |
| `ticket scan --pass P --gate G [--at T] [--notes T]` | Scan a pass at a gate; a refusal is recorded and exits 1 |
| `ticket scan-list [--pass P] [--gate G] [--result R] [--reason R] [--from-on D] [--to-on D]` | Gate scans by pass, gate, result, reason, and date |
| `ticket summary [--as-of D]` | Day counts: active passes, sales and refunds in cents, scans, refusals, points liability; exits 1 on refusals or stale passes |
| `ticket revenue [--by product\|channel\|day] [--from-on D] [--to-on D]` | Exact-cent revenue net of discount, commission, refunds, and clawback |
| `ticket gate-report [--from-on D] [--to-on D]` | Scans per gate with refusal reasons; exits 1 on any refusal |
| `ticket expiring [--as-of D] [--within-days N]` | Active passes ending within the window (default 7 days); exits 1 when any |
| `ticket points-liability [--as-of D]` | Outstanding points and the cents owed honouring them, by product |

Product kinds: `day` (exactly one validity day), `multi_day` (2-30
days), `season` (30-366 days, requires `--refund-cutoff-on`), and
`points` (`--points` spent inside a 1-366 day window). Validity
counts the first day, so a five-day pass valid from 10 January runs
through 14 January. Age bands: `child` 0-12, `youth` 13-17,
`adult` 18-64, `senior` 65 and over, measured in whole years on
the sale date; `--min-age`/`--max-age` override a product's
bounds. Money is exact integer cents and percents are whole
percents rounded half up. Channels: `window` (discount at most 10
percent), `online` (20), `partner` (30, plus a required
`--partner` name and `--commission-pct` of the amount paid, at most
50). A retired product sells no new passes.

Pass statuses: `active`, `suspended`, `lost`, `expired` (earned by
`pass-expire`), `refunded` (earned by a refund). Refunds return the
unused share of what was paid: the whole amount when the pass was
never used, otherwise pro-rata by unused days (distinct days with
an accepted scan) or remaining points, in exact cents, with the
partner commission on the refunded share clawed back. No refund
lands after the pass validity ends, and a season pass refunds
nothing after its product refund cutoff.

Gate statuses: `open`, `closed`. An accepted scan of a points pass
deducts the gate `--points-cost` (default 1); a balance below the
cost is refused `points_exhausted`. A repeat scan of the same pass
at the same gate within `--duplicate-window-minutes` (default 5, 0
disables) of the last accepted scan is refused `duplicate_scan`
and flagged `duplicate`. Other refusal reasons, in check order:
`gate_closed`, `suspended`, `lost`, `refunded`, `expired`,
`not_yet_valid`, `blackout`, `wrong_zone`. Every scan, accepted or
refused, is recorded and audited. Revenue grouped by day puts a
refund on the day it was paid; grouped by product or channel it
stays with its sale.
## Ski school and rentals

| Command | Purpose |
|---|---|
| `school instructor-add CODE --member M --cert-level L --languages en,de --disciplines ski,snowboard [--notes T]` | Register an active member as an instructor (one per member) |
| `school instructor-list [--status S] [--cert-level L] [--discipline D] [--language L] [--search T]` | Instructors with booking, student, and minute totals |
| `school instructor-show CODE` | One instructor with their bookings |
| `school instructor-status CODE STATUS` | Move active/on_leave/inactive/retired; live bookings block inactive and retired |
| `school product-add CODE --name N --kind K --discipline D --duration-minutes N --max-students N --price-cents N [--cancel-fee-pct N] [--notes T]` | Define a lesson product priced per student in exact cents |
| `school product-list [--status S] [--kind K] [--discipline D] [--search T]` | Products with booking and revenue totals |
| `school product-status CODE STATUS` | Retire a product with no live bookings (terminal) |
| `school booking-add CODE --product P --instructor I --starts-at T --students-count N [--notes T]` | Book seats; instructor overlap and session capacity are refused |
| `school booking-list [--status S] [--product P] [--instructor I] [--from-on D] [--to-on D] [--search T]` | Bookings with session seats and exact totals |
| `school booking-show CODE` | One booking with its students and rentals |
| `school booking-advance CODE STATUS` | Confirm, complete, or no-show a booking |
| `school booking-cancel CODE [--at T]` | Cancel; free at least 48 hours before the start, otherwise the fee percent is kept |
| `school student-add --booking B --name N --age N --ability-level L [--guardian-name N --guardian-phone P]` | Register a named student; minors need a guardian |
| `school item-add CODE --kind K --size S --daily-rate-cents N [--notes T]` | Register a rental fleet item |
| `school item-list [--status S] [--kind K] [--size S] [--search T]` | Fleet with rental, revenue, and damage totals |
| `school item-status CODE STATUS` | Move available/maintenance/retired; `rented` is earned by a rental |
| `school rental-out CODE --item I [--customer-name N] [--booking B] [--out-at T] [--due-at T] [--notes T]` | Send an item out, walk-in or booking-linked (due defaults to 24 hours) |
| `school rental-in CODE [--in-at T]` | Take an item back; charge is the daily rate per started 24 hours plus damage |
| `school rental-list [--status S] [--item I] [--booking B] [--overdue-only] [--as-of T] [--search T]` | Rentals with exact charges; overdue-only exits 1 when any |
| `school rental-show CODE` | One rental with its damage reports |
| `school rental-damage --rental R --description T --charge-cents N [--reported-at T]` | Report damage with an exact charge, out or returned |
| `school summary [--on D] [--as-of T]` | One day of bookings, instructor minutes, and fleet state; exits 1 on overdue rentals |
| `school revenue [--by product\|day] [--from-on D] [--to-on D]` | Lesson revenue in exact cents plus returned-rental totals |
| `school workload [--from-on D] [--to-on D]` | Per-instructor sessions, minutes, students, and gross |
| `school overdue [--as-of T]` | Rentals out past due with accrued charge; exits 1 when any |

Certification levels: `level1`, `level2`, `level3` (race coaching
needs level2 or above). Disciplines: `ski`, `snowboard`, `telemark`.
Languages are comma-separated codes from `en`, `de`, `fr`, `es`,
`it`, `ar`, `ja`, `zh`. Product kinds: `group`, `private` (exactly
one student), `kids` (students under 18), `race`. A booking total is
the per-student price times its student count, snapshotted at sale
with the cancellation fee percent. Live bookings sharing product,
instructor, and start time are one group session and share the
product capacity; any other overlap on the instructor is refused
(`instructor_overlap`, `lesson_capacity_exceeded`). Booking
statuses: `booked`, `confirmed`, `completed`, `cancelled`,
`no_show`. Cancellation at least 48 hours before the start refunds
in full; inside the window the fee percent is kept, rounded half-up
to whole cents, and the rest refunded. Ability levels: `first_time`,
`beginner`, `intermediate`, `advanced`, `expert`; a student under
18 needs `--guardian-name` and `--guardian-phone`
(`guardian_required`), and the roster may not outgrow the seats
sold (`student_roster_full`).

Rental item kinds: `skis`, `boots`, `poles`, `helmet`, `snowboard`;
statuses `available`, `rented`, `maintenance`, `retired`. A rental
snapshots the item's daily rate and charges it per started 24-hour
period (exactly 24 hours is one period, 25 hours is two), plus any
damage charges. Revenue counts a booking's total while it stands
and only the kept fee once cancelled, so gross, fees, and refunds
reconcile to the cent; instructor minutes count a group session
once however many bookings share it.

## Events and competitions

| Command | Purpose |
|---|---|
| `event add CODE --name N --kind K --zone Z --starts-at T --ends-at T --entry-fee-cents N --capacity N [--course-name N --course-length-m N --course-vertical-m N] [--protest-window-minutes N] [--notes T]` | Draft an event (race, freestyle, enduro, festival, clinic) |
| `event list [--status S] [--kind K] [--zone Z] [--search T]` | Events with entry, result, protest, and money counts |
| `event show CODE` | One event with its officials |
| `event update CODE [--name N] [--entry-fee-cents N] [--capacity N] [--notes T]` | Correct an event; the fee locks once it leaves draft |
| `event status CODE open\|running\|completed\|cancelled [--reason T]` | Move an event; `full` is earned by capacity, never set by hand |
| `event course-set CODE --course-name N --course-length-m N [--course-vertical-m N]` | Set the course while drafting; it locks once entries open |
| `event official-assign --event E --member M --role R [--notes T]` | Assign a member official (course setter and safety lead must differ) |
| `event official-list [--event E] [--role R]` | Event officials by event and role |
| `event official-remove --event E --member M --role R` | Remove an official; the last required one locks once open |
| `event entry-add CODE --event E --entrant N --birth-date D --sex S [--bib N] [--fee-paid-cents N] [--entered-on D] [--no-waitlist] [--notes T]` | Enter a racer; exact fee, category from age and sex, waitlist when full |
| `event entry-list [--event E] [--status S] [--category C] [--search T]` | Entries with waitlist positions |
| `event entry-show CODE` | One entry with its result and protests |
| `event entry-withdraw CODE [--on D] [--reason T]` | Withdraw before the start; full refund and waitlist promotion |
| `event check-in CODE [--bib N] [--at T]` | Check an entered racer in, issuing or confirming their bib |
| `event result-record --entry E --outcome O [--finish-time-ms N] [--at T] [--notes T]` | Record a finish in exact milliseconds, or DNF, DQ, or DNS |
| `event result-list --event E [--category C] [--outcome O]` | Ranked results with ties and exact gaps to the winner |
| `event podium --event E` | Top three ranks of every category; ties widen the podium |
| `event protest-file CODE --entry E --filed-by N --grounds T [--at T] [--notes T]` | Protest one result inside the protest window |
| `event protest-decide CODE --decision upheld\|rejected [--outcome O] [--finish-time-ms N] [--at T] [--decision-notes T]` | Uphold with an audited amendment, or reject; final either way |
| `event protest-list [--event E] [--status S]` | Protests by event and status |
| `event summary [--as-of D]` | Event counts for a day; exits 1 on open protests or unresulted racers |
| `event entries-report [--event E]` | Entries by event and category; exits 1 on a live waitlist |
| `event results-report [--event E]` | Outcomes per event; exits 1 on unresulted racers or open protests |
| `event revenue [--by event\|kind\|day] [--from-on D] [--to-on D]` | Exact-cent entry revenue, refunds staying with their entry |

An event opens only with a course set and a course setter and a
safety lead assigned to different members. Categories come from age
on the start date and sex (`u12`, `u16`, `u18`, `senior`, `masters`,
each `_female` or `_male`); minimum ages by kind are race and
freestyle 8, enduro 14, clinic 4, festival none. Entries pay the fee
exactly in cents; a full event waitlists new entries unless
`--no-waitlist` refuses them, and a withdrawal refunds in full and
promotes the waitlist head in the same transaction. Starting an
event refunds the waitlist. Finish times are exact integer
milliseconds, tied finishers share a rank (1, 2, 2, 4), and
completing requires every confirmed entry resulted (DNS counts) with
no open protest. Protests file within `--protest-window-minutes`
(default 30) of the scheduled end; an upheld protest amends the
result with the old and new values audited. Cancelling refunds every
live entry exactly what it paid less what it was already refunded.
## Guest services

| Command | Purpose |
|---|---|
| `guest lost-add CODE --kind K --description T --detail T --zone Z --storage T [--found-at T] [--finder N] [--estimated-value-cents N] [--retention-days N] [--notes T]` | Register found property with its distinguishing detail and storage location |
| `guest lost-list [--status S] [--kind K] [--zone Z] [--valuable-only] [--as-of D] [--search T]` | Lost property with days stored, days past retention, and disposal eligibility |
| `guest lost-show CODE [--as-of D]` | One lost item with its claim, return, or disposal outcome |
| `guest lost-claim CODE --claimant N --proof T [--at T]` | Claim an item; the proof must match its distinguishing detail |
| `guest lost-return CODE [--at T] [--supervisor-note T]` | Hand a claimed item back; valuable items need a supervisor note |
| `guest lost-dispose CODE --method M [--on D] [--supervisor-note T]` | Dispose of an unclaimed item once retention has elapsed |
| `guest feedback-add CODE [--kind K] --channel C --category C [--severity S] --guest N [--contact T] --summary T [--received-at T] [--notes T]` | Record praise, feedback, or a complaint; exact SLA deadlines are set from severity |
| `guest feedback-list [--status S] [--kind K] [--category C] [--severity S] [--channel C] [--overdue-only] [--as-of T] [--search T]` | Guest feedback with response delay and SLA verdicts; overdue-only exits 1 while any breach stands |
| `guest feedback-show CODE` | One feedback report with its response, escalation, and close outcome |
| `guest feedback-respond CODE --response T [--at T]` | Record the first response against its SLA deadline |
| `guest feedback-escalate CODE --reason T [--at T]` | Escalate a report one level, at most three, with a reason |
| `guest feedback-close CODE [--at T] [--satisfaction-score N]` | Close a report; complaints need a recorded response and a 1-5 satisfaction score |
| `guest access-add CODE --guest N --kind K --starts-at T --ends-at T [--equipment I] [--companions N] [--needs T] [--notes T]` | Book an accessibility request; sit-ski and equipment link rental inventory by code |
| `guest access-list [--status S] [--kind K] [--guide M] [--equipment I] [--from-on D] [--to-on D] [--unassigned-only] [--search T]` | Accessibility requests; unassigned-only exits 1 while a lesson or tour waits for a guide |
| `guest access-show CODE` | One accessibility request with its guide and linked inventory |
| `guest access-assign CODE --guide M` | Assign a guide member; overlapping guide bookings are refused |
| `guest access-advance CODE STATUS [--at T]` | Confirm, complete, cancel, or no-show an accessibility request |
| `guest group-add CODE --kind K --name N --contact N --visit-on D --headcount N [--chaperone-count N] [--lunch-per-person-cents N] [--equipment-per-person-cents N] [--duration-hours N] [--notes T]` | Book a group visit with exact headcount, chaperones, and per-guest bundles |
| `guest group-list [--status S] [--kind K] [--from-on D] [--to-on D] [--search T]` | Group visits with chaperone shortfall and exact-cent totals |
| `guest group-show CODE` | One group visit with its ratio and pricing |
| `guest group-update CODE [--headcount N] [--chaperone-count N] [--lunch-per-person-cents N] [--equipment-per-person-cents N] [--visit-on D] [--contact N] [--notes T]` | Settle a booked group's numbers; totals reprice exactly |
| `guest group-advance CODE STATUS [--on D]` | Confirm (chaperone ratio met), complete, or cancel a group visit |
| `guest summary [--as-of T]` | Guest-services counts; exits 1 while overdue feedback, retention-eligible property, or unassigned requests stand |
| `guest sla-report [--as-of T]` | Feedback past a response or resolution deadline with exact overdue minutes and hours; exits 1 when any |
| `guest retention-report [--as-of D]` | Stored property at or past retention with exact days past; exits 1 when any |
| `guest satisfaction-report [--from-on D] [--to-on D] [--category C]` | Closed-report satisfaction distribution and exact average hundredths |

Lost item kinds: `phone`, `wallet`, `keys`, `card`, `document`,
`glove`, `goggles`, `helmet`, `ski`, `snowboard`, `pole`, `bag`,
`clothing`, `other`. An item is valuable when its kind is `phone`,
`wallet`, `keys`, `card`, or `document`, or its estimated value
reaches 10,000 cents; valuable items leave storage only under a
`--supervisor-note`. Retention is whole days from the found date
(90 for valuable kinds, 60 for helmet/ski/snowboard/bag, 30
otherwise, `--retention-days` overrides): an item found 1 January
with 30 retention days may first be disposed of on 31 January,
and never while a claim stands (`item_claimed`,
`retention_not_elapsed`). A claim's `--proof` must match the
`--detail` recorded at intake, case and whitespace aside
(`proof_mismatch`); `returned` is earned by that claim, and
disposal methods are `donated`, `recycled`, `destroyed`, and
`transferred`.

Feedback kinds: `praise`, `feedback`, `complaint`; channels
`in_person`, `phone`, `email`, `online`, `survey`, `social`;
categories `lifts`, `grooming`, `staff`, `facilities`, `food`,
`safety`, `ticketing`, `lessons`, `other`. Severity fixes exact
response/resolution SLA hours from receipt: `critical` 2/24,
`high` 8/72, `normal` 24/168, `low` 72/336. The first response is
recorded once (`already_responded`) with its whole-minute delay;
escalation raises the level to at most three. A complaint closes
only after a response stands (`response_required`) and with a
whole `--satisfaction-score` from 1 to 5; praise and feedback may
close without either.

Accessibility kinds: `adaptive_lesson`, `sit_ski`,
`adaptive_equipment`, `guided_tour`, booked for 15 to 720 whole
minutes. Sit-ski and equipment requests require `--equipment`
naming a rental fleet item, held for the window; lessons and
tours confirm only with a guide member assigned
(`guide_required`). Live requests hold guide and inventory alike:
an overlapping booking of either is refused (`guide_overlap`,
`equipment_overlap`), while back-to-back windows sharing an
endpoint stand. Statuses: `requested`, `assigned`, `confirmed`,
`completed` (earned from confirmed), `cancelled`, `no_show`.

Group kinds: `school`, `corporate`, `community`, `club`, with
chaperone ratios of 10, 25, 15, and 20 guests per chaperone; the
requirement rounds up, so 21 school guests need three chaperones,
and confirmation is refused until the ratio stands met
(`chaperone_ratio_not_met`). Lunch and equipment bundles price
per guest in exact cents, chaperones uncharged, with a group
discount of 5 percent from 25 guests and 10 percent from 50,
rounded half up to the cent. Only booked groups update; a group
completes no earlier than its visit date. Satisfaction averages
are exact hundredths (`average_score_x100`), never floats.
## On-mountain dining

| Command | Purpose |
|---|---|
| `dining venue-add CODE --name N --kind K --zone Z --seats N [--status S] [--notes T]` | Register a venue; `open` is refused until an item is available |
| `dining venue-list [--status S] [--kind K] [--zone Z] [--search T]` | Venues with menu, item, tab, and low-stock counts |
| `dining venue-show CODE` | One venue with menus, items, roster, and low stock |
| `dining venue-update CODE [--name N] [--kind K] [--seats N] [--status S] [--notes T]` | Correct a venue, resize seats, or open/close it |
| `dining menu-add CODE --venue V --name N --service S [--starts-minute N] [--ends-minute N] [--notes T]` | Add a service menu; window defaults per service |
| `dining menu-list [--venue V] [--service S] [--search T]` | Menus with item counts and exact-cent price range |
| `dining item-add CODE --menu M --name N --category C --price-cents N [--allergens a,b] [--dietary a,b] [--prep-minutes N] [--unavailable] [--notes T]` | Add a menu item with allergen and dietary sets |
| `dining item-list [--venue V] [--menu M] [--category C] [--dietary D] [--exclude-allergen A] [--available-only] [--search T]` | Items by venue, menu, category, dietary flag, allergen-free |
| `dining item-update CODE [--name N] [--category C] [--price-cents N] [--prep-minutes N] [--allergens a,b] [--dietary a,b] [--available\|--unavailable] [--notes T]` | Reprice an item, restate its sets, or 86 / un-86 it |
| `dining reservation-add CODE --venue V --guest N --party-size N --starts-at T [--duration-minutes N] [--contact T] [--notes T]` | Book a party; overlapping parties share the venue seats |
| `dining reservation-list [--venue V] [--status S] [--from-on D] [--to-on D] [--search T]` | Reservations with overlapping party size and guest no-shows |
| `dining reservation-status CODE STATUS [--reason T]` | Seat, complete, cancel (reason required), or no-show a party |
| `dining tab-open CODE --venue V --guest N --covers N [--table T] [--reservation R] [--tax-bps N] [--opened-at T] [--notes T]` | Open a tab at an open venue, walk-in or by reservation |
| `dining tab-list [--venue V] [--status S] [--from-on D] [--to-on D] [--search T]` | Tabs with exact subtotal, comp, tax, total, paid, balance |
| `dining tab-show CODE` | One tab with its lines, adjustments, and payments |
| `dining tab-item-add --tab T --item I [--quantity N]` | Order an available item at menu price; lines snapshot price |
| `dining tab-adjust CODE --kind comp\|tip\|void [--amount-cents N] [--reason T] [--at T]` | Comp (before tax), tip (after tax), or void a tab |
| `dining tab-split CODE --ways N` | Split the total into exact-cent shares, remainder cents first |
| `dining tab-pay CODE --amount-cents N [--method M] [--reference T] [--paid-at T]` | Pay toward a tab; `paid` is earned when payments cover it |
| `dining ingredient-add CODE --venue V --name N --unit U [--stock-units N] [--par-units N] [--cost-cents-per-unit N] [--notes T]` | Register an ingredient with stock, par level, unit cost |
| `dining ingredient-list [--venue V] [--unit U] [--low-only] [--search T]` | Ingredients with low-stock shortfalls; `--low-only` exits 1 when any |
| `dining stock-adjust --ingredient I --delta-units N [--kind K] [--reason T] [--at T]` | Receive, use, recount, or transfer stock by signed units |
| `dining waste-add --ingredient I --units N [--kind K] [--reason T] [--at T]` | Log waste, spoilage, breakage, or expiry (reason required) |
| `dining roster-add --venue V --member M --role R --starts-at T --ends-at T [--notes T]` | Roster an active member at a venue; overlaps refused |
| `dining roster-list [--venue V] [--member M] [--role R] [--from-on D] [--to-on D]` | Venue roster shifts with exact minutes |
| `dining summary [--as-of D]` | Day counts, covers, revenue, waste, low stock; exits 1 on problems |
| `dining revenue [--by venue\|day] [--from-on D] [--to-on D]` | Paid-tab revenue and covers, waste cents alongside |
| `dining waste-report [--venue V] [--from-on D] [--to-on D]` | Waste by venue and kind in units and cents; exits 1 on any |

Venue kinds: `restaurant`, `cafe`, `bar`, `food_truck`. Venue
statuses: `open`, `closed`, `seasonal`. Opening is earned: a venue
opens only with at least one available menu item, and 86-ing the
last available item of an open venue is refused
(`venue_no_available_items`, `venue_last_available_item`). Seasonal
venues take reservations and roster shifts but open no tabs; closed
venues take neither reservations nor tabs. Seats cannot shrink
below a party already promised a table or a tab already seated
(`seats_below_bookings`). Menu services: `breakfast`, `lunch`,
`dinner`, `bar`, `all_day`, with windows in exact minutes after
midnight (dinner defaults to 1020-1320). Item categories:
`starter`, `main`, `side`, `dessert`, `drink`. Allergens: `gluten`,
`dairy`, `egg`, `soy`, `peanut`, `tree_nut`, `shellfish`, `fish`,
`sesame`, `mustard`, `celery`, `sulfites`. Dietary flags:
`vegetarian`, `vegan`, `gluten_free`, `dairy_free`, `halal`,
`kosher`. Sets are comma-separated, stored in vocabulary order;
unknown or repeated values are refused.

Reservation statuses: `booked`, `seated`, `completed`, `cancelled`,
`no_show`. Overlapping booked/seated parties at one venue share its
seats (`reservation_capacity_exceeded`); windows that merely touch
do not overlap. Cancelling requires `--reason`; no-shows are
terminal and counted against the guest name on later bookings.
Opening a tab against a booked reservation seats it. Tab statuses:
`open`, `paid`, `voided`. Money is exact integer cents and tax is
exact basis points (default 875, rounded half up per tab): subtotal
from lines, comps subtracted before tax, tip added after tax.
`paid` is earned only when payments cover the total; overpayment
is recorded as `change_cents`. A fully comped tab with lines
settles at zero. Comps and voids require `--reason` and are audited
with the actor; a void is refused once any payment has landed
(`tab_has_payments`). Splitting divides the total into exact-cent
shares whose remainder cents land one each on the first shares.
Payment methods: `cash`, `card`, `room_charge`, `voucher`.

Ingredient units: `gram`, `millilitre`, `piece`, `portion`,
`bottle`, counted in exact integer units with a par level; below
par is low stock with an exact shortfall. Stock movements:
`receive`, `use`, `count_correction`, `transfer_in`,
`transfer_out`, plus the waste family `waste`, `spoilage`,
`breakage`, `expired`, each recording the signed delta, stock
after, and exact-cent cost; stock never goes below zero
(`insufficient_stock`). Roster roles: `server`, `cook`,
`bartender`, `host`, `manager`, `barista`; only active members,
and one member cannot hold overlapping shifts at any venue
(`roster_overlap`).

## Parking and shuttle transport

| Command | Purpose |
|---|---|
| `parking lot-add CODE --name N --zone Z --capacity N [--ev-spaces N] [--accessible-spaces N] [--status S] [--hourly-cents N] [--overstay-cents-per-hour N] [--lost-ticket-fee-cents N] [--grace-minutes N] [--max-stay-minutes N] [--notes T]` | Register a lot; EV/accessible spaces are subsets of capacity |
| `parking lot-list [--status S] [--zone Z] [--full-only] [--search T]` | Lots with live occupancy and free spaces; `--full-only` exits 1 when any |
| `parking lot-show CODE` | One lot with its permits, vehicles inside, and open incidents |
| `parking lot-update CODE [--name N] [--capacity N] [--ev-spaces N] [--accessible-spaces N] [--status S] [--hourly-cents N] [--overstay-cents-per-hour N] [--lost-ticket-fee-cents N] [--grace-minutes N] [--max-stay-minutes N] [--notes T]` | Correct, resize, reprice, or close a lot; never below occupancy |
| `parking permit-add CODE --kind K --plate P --holder N --valid-from D --valid-until D --price-cents N [--lot L] [--sold-on D] [--notes T]` | Sell a season, day, or employee permit for one plate |
| `parking permit-list [--kind K] [--status S] [--lot L] [--plate P] [--active-only] [--as-of D] [--search T]` | Permits with derived activity on a date |
| `parking permit-refund CODE [--refund-on D] [--reason T]` | Refund unused validity pro-rata; reason required |
| `parking entry-add CODE --lot L --plate P [--space-kind K] [--entered-at T] [--notes T]` | Scan a plate in; full lots and duplicate plates refused |
| `parking entry-list [--lot L] [--status S] [--plate P] [--from-on D] [--to-on D] [--search T]` | Entry scans with permit coverage and settled charges |
| `parking entry-exit CODE [--exited-at T] [--lost-ticket]` | Scan out and settle hourly, overstay, or lost-ticket cents |
| `parking route-add CODE --name N --origin T --destination T [--status S] [--notes T]` | Register a shuttle route |
| `parking route-list [--status S] [--search T]` | Routes with stop, schedule, run, and passenger counts |
| `parking stop-add CODE --route R --name N --sequence N [--minute-offset N] [--lot L] [--notes T]` | Add a sequenced stop; offsets rise with sequence |
| `parking stop-list [--route R] [--lot L] [--search T]` | Stops in route sequence |
| `parking schedule-add CODE --route R --day-kind K --first-minute N --last-minute N --headway-minutes N [--notes T]` | Add a headway schedule window for a day kind |
| `parking run-add CODE --route R --driver M --vehicle-code V --scheduled-start T --scheduled-end T --seats N [--notes T]` | Schedule a run with an active driver and a vehicle |
| `parking run-list [--route R] [--driver M] [--status S] [--from-on D] [--to-on D]` | Runs with actual minutes and signed delay |
| `parking run-complete CODE [--actual-start T] [--actual-end T] [--boarded N] [--alighted N] [--cancelled]` | Finish a run with passengers and delay, or cancel it |
| `parking incident-add CODE --lot L --kind K --description T [--plate P] [--severity S] [--occurred-at T] [--notes T]` | Log a lot incident |
| `parking incident-list [--lot L] [--status S] [--kind K] [--severity S] [--from-on D] [--to-on D] [--search T]` | Lot incidents with tow company, fee, and resolution |
| `parking incident-resolve CODE --outcome O [--resolution T] [--resolved-at T] [--tow-company T] [--tow-fee-cents N]` | Resolve an incident or tow its vehicle, closing its entry |
| `parking summary [--as-of D]` | Day counts, occupancy, money, runs; exits 1 on problems |
| `parking occupancy [--lot L]` | Live occupancy per lot; exits 1 when any lot is full |
| `parking revenue [--by lot\|day] [--from-on D] [--to-on D]` | Permit, exit, and tow cents, refunds netted |
| `parking shuttle-report [--route R] [--from-on D] [--to-on D]` | Runs, passengers, load, and delay per route; exits 1 on problems |

Lot statuses: `open`, `closed`, `maintenance`. Closing stops new
entries; vehicles inside may always leave. Occupancy is counted
from entry scans still inside, so `is_full` is earned by vehicles
present and an exit frees the space at once (`lot_full`,
`standard_spaces_full`, `ev_spaces_full`, `accessible_spaces_full`).
Capacity and space counts never shrink below the vehicles inside
(`capacity_below_occupancy`). Money is exact integer cents: hourly
base per started hour past the grace minutes, overstay per started
hour past the max stay (zero max stay means no limit), and a flat
lost-ticket fee that replaces the base while a proven overstay
still stands.

Permit kinds: `season`, `day` (exactly one day), `employee`. A
permit binds one plate, optionally one lot (no lot means every
lot), and is active only inside its validity window and while
unrefunded. One plate may not hold overlapping permits that could
cover the same lot (`permit_overlap`). The covering permit binds at
entry scan, so a later refund cannot rewrite a stay under way, and
it covers the hourly base but never an overstay. Refunding returns
the pro-rata share of the days after the refund day, rounded half
up, or every cent before the window opens; a reason is required.

Shuttle routes are `active` or `suspended` (suspended takes no new
runs). Stop sequences are unique per route and minute offsets rise
with sequence (`duplicate_stop_sequence`,
`stop_offset_out_of_order`). Schedules carry a headway in exact
minutes over a minute-of-day window for `daily`, `weekday`, or
`weekend`; windows that could govern the same morning may not
overlap (`schedule_overlap`), and departures count whole headways
inside the window. Runs bind an active member as driver and a
vehicle code; neither may hold overlapping runs (`run_overlap`).
Finishing records boarded/alighted passengers (nobody alights who
never boarded) and a signed delay in whole minutes, negative when
early; cancelling keeps the run as history with no passengers.

Incident kinds: `abandoned`, `blocked`, `break_in`, `collision`,
`spill`, `violation`; severities `minor`, `major`, `critical`.
Resolving states what was done; towing names the company and exact
fee and closes the matching inside entry in the same transaction,
so occupancy never counts a car already on the truck. Revenue by
lot carries all-lots permits under `ALL`; refunds net on the day
paid back. Occupancy and load percentages are exact tenths
(`occupancy_pct_x10`, `load_pct_x10`), never floats.
## Retail shops

| Command | Purpose |
|---|---|
| `retail shop-add CODE --name N --kind K --zone Z [--status S] [--notes T]` | Register a shop; `open` is refused until a product is stocked |
| `retail shop-list [--status S] [--kind K] [--zone Z] [--search T]` | Shops with product, stock, and low-stock counts |
| `retail shop-show CODE` | One shop with products, low stock, open sales, and orders |
| `retail shop-update CODE [--name N] [--kind K] [--status S] [--notes T]` | Correct a shop or open/close it; open sales block closing |
| `retail product-add CODE --shop S --name N --category C --price-cents N [--cost-cents N] [--tax-bps N] [--stock-units N] [--reorder-point N] [--status S] [--notes T]` | Add a SKU with exact-cent price/cost, tax, stock, reorder point |
| `retail product-list [--shop S] [--category C] [--status S] [--low-only] [--search T]` | Products with margin and shortfalls; `--low-only` exits 1 when any |
| `retail product-update CODE [--name N] [--category C] [--price-cents N] [--cost-cents N] [--tax-bps N] [--reorder-point N] [--status S] [--notes T]` | Reprice a SKU or discontinue it; stock moves only by movement |
| `retail sale-add CODE --shop S [--customer N] [--discount-pct N] [--discount-reason T] [--opened-at T] [--notes T]` | Open a sale at an open shop; discount capped at 50 percent |
| `retail sale-line-add --sale S --product P [--quantity N] [--at T]` | Ring a product at shelf price; stock leaves the shelf now |
| `retail sale-list [--shop S] [--status S] [--from-on D] [--to-on D] [--search T]` | Sales with exact gross, discount, tax, total, paid, balance |
| `retail sale-show CODE` | One sale as a receipt with lines, payments, and returns |
| `retail sale-pay CODE --amount-cents N [--method M] [--reference T] [--paid-at T]` | Pay toward a sale; `completed` is earned when payments cover it |
| `retail sale-void CODE [--reason T] [--at T]` | Void an open unpaid sale (reason required); stock goes back |
| `retail return-add CODE --sale S --product P --quantity N [--condition C] [--method M] [--reason T] [--exchange-product P] [--exchange-quantity N] [--returned-at T] [--notes T]` | Return or exchange within 30 days; exact refund, restock or damaged |
| `retail stock-count --product P --counted-units N [--reason T] [--at T]` | Count the shelf; exact variance, shortfall is shrinkage |
| `retail stock-adjust --product P --delta-units N [--kind K] [--reason T] [--at T]` | Receive, damage, shrink, correct, or transfer stock |
| `retail supplier-add CODE --name N [--contact T] [--lead-days N] [--status S] [--notes T]` | Register a supplier with lead days |
| `retail po-add CODE --supplier S --shop S [--expected-on D] [--notes T]` | Raise a purchase order against an active supplier |
| `retail po-line-add --order O --product P --quantity N --unit-cost-cents N` | Add an expected-cost line to an open order |
| `retail po-list [--shop S] [--supplier S] [--status S] [--search T]` | Orders with outstanding units and cost variance |
| `retail po-show CODE` | One purchase order with its lines |
| `retail po-receive CODE --product P --quantity N [--actual-unit-cost-cents N] [--at T]` | Receive in part or full; actual cost variance is exact |
| `retail summary [--as-of D]` | Day counts, revenue, margin, low stock; exits 1 on problems |
| `retail revenue [--by shop\|category\|day] [--from-on D] [--to-on D]` | Completed-sale revenue and margin, refunds alongside |
| `retail shrinkage-report [--shop S] [--from-on D] [--to-on D]` | Damage, shrinkage, count losses by shop/kind; exits 1 on any |

Shop kinds: `ski_shop`, `souvenir`, `apparel`, `grocery`,
`demo_center`. Shop statuses: `open`, `closed`, `seasonal`.
Opening is earned: a shop opens only with at least one stocked
active product (`shop_no_stocked_products`), discontinuing the
last stocked product of an open shop is refused
(`shop_last_stocked_product`), and closing over open sales is
refused (`shop_has_open_sales`). Product categories: `skis`,
`boots`, `apparel`, `accessories`, `souvenirs`, `food`, `demo`.
Money is exact integer cents and tax is exact basis points per
product (default 875, rounded half up per sale line); at or
below the reorder point is low stock with an exact shortfall.
Stock never goes negative (`insufficient_stock`) and moves only
through sales, returns, counts, adjustments, and receipts, each
leaving a movement row.

Sale statuses: `open`, `completed`, `voided`. Discounts are
whole percents capped at 50, with a reason required past the
10 percent staff rate; discount comes off before tax. Lines
snapshot price, cost, and tax, and take stock as they are rung
up. `completed` is earned only when payments cover the total;
cash may overpay with change recorded, other methods may not
exceed the balance (`payment_exceeds_balance`). Payment
methods: `cash`, `card`, `gift_card`, `room_charge`. A void
requires a reason, restores stock, and is refused once paid
(`sale_has_payments`). Returns land within 30 whole days of
completion (`return_window_expired`), never past units sold
less units already returned (`return_exceeds_sold`), and refund
the exact cumulative pro-rata share of the line total, discount
and tax included. Restockable units return to the shelf;
damaged units book as shrinkage at cost. An exchange rings the
replacement at shelf price plus tax and nets against the
refund. Stock movements: `receive`, `damage`, `shrinkage`,
`correction`, `transfer_in`, `transfer_out`, plus sale, void,
return, count, exchange, and receipt kinds; the loss family
requires a reason. Purchase orders move `open` to `partial` to
`received` only as units land, over-receiving is refused
(`receive_exceeds_ordered`), and cost variance is actual less
expected in exact cents.
## Guided tours and snowcat tours

| Command | Purpose |
|---|---|
| `tour product-add CODE --name N --kind K --duration-minutes N --capacity N --price-cents N [--min-age N] [--ability-level L] [--notes T]` | Register a tour product; price is exact cents per guest |
| `tour product-list [--kind K] [--status S] [--search T]` | Products with departure, live guest, and net revenue counts |
| `tour product-show CODE` | One product with its departures |
| `tour product-update CODE [--name N] [--duration-minutes N] [--capacity N] [--price-cents N] [--min-age N] [--ability-level L] [--status S] [--notes T]` | Reprice, resize, or retire a product; kind is identity |
| `tour departure-add CODE --product P --guide M --starts-at T [--vehicle V] [--notes T]` | Schedule a departure; capacity and duration snapshot from the product |
| `tour departure-list [--product P] [--guide M] [--kind K] [--status S] [--from-on D] [--to-on D] [--search T]` | Departures with manifest, seats left, derived full, guide qualification |
| `tour departure-show CODE` | One departure with bookings, equipment, and incidents |
| `tour departure-status CODE STATUS [--reason T]` | Confirm (earned), weather-hold, resume, depart, complete, or cancel with full refunds |
| `tour booking-add CODE --departure D --guest N --party-size N --ability-level L --youngest-age N [--waiver-signed] [--contact T] [--notes T]` | Book a party; ability and age attested, group discount exact cents |
| `tour booking-list [--departure D] [--status S] [--from-on D] [--to-on D] [--search T]` | Bookings with exact money, waiver state, and guest no-show history |
| `tour booking-show CODE` | One booking with its equipment issue |
| `tour booking-cancel CODE [--reason T] [--at T]` | Cancel on the exact notice tier; reason required |
| `tour booking-waiver CODE [--at T]` | Record a party's signed waiver |
| `tour booking-check-in CODE [--at T]` | Check in a waivered party on a confirmed departure |
| `tour booking-no-show CODE [--reason T] [--at T]` | Mark a party no-show; the whole total stays as the fee |
| `tour equipment-issue --booking B [--beacon N] [--shovel N] [--probe N] [--at T] [--notes T]` | Issue avalanche kit counts to a checked-in party, once per booking |
| `tour equipment-return --booking B [--beacon-returned N] [--shovel-returned N] [--probe-returned N] [--beacon-lost N] [--shovel-lost N] [--probe-lost N] [--at T]` | Record returned and lost kit; loss fees exact cents |
| `tour equipment-list [--departure D] [--status S] [--outstanding-only]` | Kit issues with outstanding counts; `--outstanding-only` exits 1 when any |
| `tour incident-add CODE --departure D --kind K --severity S --description T [--occurred-at T] [--guests-affected N] [--turnaround-minutes N] [--notes T]` | Log an incident or turnaround against a departure |
| `tour incident-list [--departure D] [--kind K] [--severity S] [--from-on D] [--to-on D]` | Incident and turnaround log; exits 1 on serious or critical entries |
| `tour summary [--as-of D]` | Day counts, revenue, holds, waivers, kit, incidents; exits 1 on problems |
| `tour revenue [--by product\|kind\|day] [--from-on D] [--to-on D]` | Booking revenue with refunds and fees shown; exits 1 on any refund |
| `tour occupancy [--from-on D] [--to-on D]` | Per-departure fullness; exits 1 on weather holds or unsigned waivers |
| `tour guide-load [--from-on D] [--to-on D]` | Tour minutes per guide per day; exits 1 when a guide is overloaded |

Product kinds: `snowcat`, `guided_ski`, `snowshoe`, `night`, with
exact duration minutes, capacity, per-guest price in cents, minimum
age, and required ability level (`first_time`, `beginner`,
`intermediate`, `advanced`, `expert`). Retiring a product stops new
departures; scheduled departures keep their snapshotted capacity
and duration, and bookings keep their snapshotted price. Only
snowcat departures take a vehicle, and it must be a snowcat in
service (`vehicle_required`, `vehicle_not_snowcat`,
`vehicle_not_in_service`, `vehicle_not_applicable`). A guide or
vehicle cannot hold overlapping departures (`departure_overlap`);
windows that merely touch are fine.

Departure statuses: `scheduled`, `confirmed`, `weather_hold`,
`departed`, `completed`, `cancelled`. Confirmation is earned: the
guide must hold the certifications the kind requires, valid on the
departure date (snowcat `patrol`+`first_aid`, guided ski adds
`avalanche_level_2`, snowshoe `patrol`+`avalanche_level_1`, night
adds `first_aid`), at least one live booking must be on the
manifest, and every live booking must have a signed waiver
(`guide_not_qualified`, `departure_no_bookings`,
`waiver_incomplete`). A weather hold requires `--reason` and
returns through `scheduled`, so confirmation is re-earned.
Departing requires a checked-in manifest with nobody merely booked
(`manifest_not_checked_in`). Cancelling requires `--reason` and
refunds every live booking in full in the same transaction.
`is_full`, `seats_left`, and `occupancy_pct_x10` are derived from
live guests against snapshotted capacity, never stored.

Booking statuses: `booked`, `checked_in`, `no_show`, `cancelled`.
Parties attest ability at or above the product requirement
(`ability_below_required`) and a youngest age at or above its
minimum (`below_min_age`); a party that would overfill the
departure is refused with the seats left (`capacity_exceeded`).
Money is exact integer cents: gross is price times party size, the
group discount is 5 percent from five guests and 10 percent from
eight, rounded half up, and total is gross minus discount. A
booking on an already-confirmed departure must arrive with
`--waiver-signed` (`waiver_required`), and check-in requires a
signed waiver on a confirmed departure. Guest cancellation tiers
by whole hours before the start: free at 72 or more, 25 percent
kept from 24, 50 percent inside the last day, refused at or after
the start (`cancellation_after_start`); fee plus refund always
equals the total. A no-show keeps the whole total as its fee and
follows the guest name on later bookings.

Equipment issues once per checked-in booking, at most one of each
kind per guest; returns accumulate, no kind may account for more
than was issued (`return_exceeds_issued`), and lost units price at
exact replacement cents (beacon 25000, shovel 8000, probe 12000).
An issue is `returned` only when nothing is outstanding. Incident
kinds: `incident`, `turnaround`, `weather`, `medical`,
`mechanical`, `wildlife`, `other`, with severities `minor`,
`moderate`, `serious`, `critical`; a turnaround states the exact
minutes it cost. A guide over 600 tour minutes in a day is
overloaded in `tour guide-load`.

## Childcare and kids club

| Command | Purpose |
|---|---|
| `kids room-add CODE --name N --zone Z --age-band B --capacity N [--notes T]` | Register a room for one age band; capacity capped by the band |
| `kids room-list [--zone Z] [--age-band B] [--status S] [--search T]` | Rooms with present children and live enrolment counts |
| `kids room-update CODE [--name N] [--capacity N] [--notes T]` | Rename or resize a room inside its band ceiling |
| `kids room-status CODE STATUS [--reason T] [--on D]` | Open earned by ratio cover, close, or maintenance with reason |
| `kids programme-add CODE --name N --kind K --price-cents N --min-age-months N --max-age-months N --start-minute N --end-minute N [--late-fee-cents N] [--notes T]` | Register a half or full day; price and late fee exact cents |
| `kids programme-list [--kind K] [--status S] [--search T]` | Programmes with enrolment and net revenue counts |
| `kids programme-update CODE [--name N] [--price-cents N] [--min-age-months N] [--max-age-months N] [--start-minute N] [--end-minute N] [--late-fee-cents N] [--status S] [--notes T]` | Reprice, retime, or retire a programme; kind is identity |
| `kids enrolment-add CODE --programme P --room R --child N --birth-date D --session-date D --guardian N [--guardian-contact T] [--allergies T] [--medical-notes T] [--notes T]` | Enrol a child; exact age months, seat, sibling discount exact |
| `kids enrolment-list [--programme P] [--room R] [--status S] [--from-on D] [--to-on D] [--search T]` | Enrolments with exact money, pickups, and attendance state |
| `kids enrolment-show CODE` | One enrolment with pickups, attendance, and incidents |
| `kids enrolment-cancel CODE [--reason T] [--at T]` | Cancel on the exact day tier, reason required |
| `kids pickup-add --enrolment E --name N [--relationship R] [--phone T] [--notes T]` | Authorise one more person to collect a child |
| `kids pickup-remove --enrolment E --name N [--reason T]` | Withdraw a pickup's authority at once, reason required |
| `kids carer-assign --room R --member M [--role R] [--duty-date D] [--at T] [--notes T]` | Sign a qualified member in to a room for a duty day |
| `kids carer-list [--room R] [--member M] [--role R] [--status S] [--from-on D] [--to-on D]` | Carer duty rows with required certifications |
| `kids carer-sign-out --room R --member M [--duty-date D] [--at T]` | Sign a carer out unless children still need their cover |
| `kids check-in CODE [--at T] [--notes T]` | Check a child in to an open, ratio-covered room |
| `kids check-out CODE --pickup N [--at T]` | Release only to an authorised pickup; late fee exact |
| `kids attendance-list [--room R] [--status S] [--from-on D] [--to-on D] [--search T]` | Attendance rows; `--status present` exits 1 while any child is in |
| `kids incident-add CODE --enrolment E --kind K --severity S --description T [--occurred-at T] [--action-taken T] [--parent-notified] [--notes T]` | Log an incident or illness against an enrolment |
| `kids incident-list [--enrolment E] [--kind K] [--severity S] [--unnotified-only] [--from-on D] [--to-on D]` | Incident log; exits 1 on serious or unnotified entries |
| `kids incident-notify CODE [--at T]` | Mark the parent told about an incident |
| `kids summary [--as-of D]` | Club day counts, revenue, incidents; exits 1 on problems |
| `kids attendance-report [--from-on D] [--to-on D]` | Per-day arrivals, collections, lateness; exits 1 on problems |
| `kids ratio-report [--as-of D]` | Per-room ratio cover for a day; exits 1 on breaches |
| `kids revenue [--by programme\|kind\|room\|day] [--from-on D] [--to-on D]` | Enrolment revenue with discounts, refunds, late fees; exits 1 on refunds |

Age bands: `infant` (6-17 months, 3 children per carer, rooms to
9), `toddler` (18-35, 4 per carer, to 12), `preschool` (36-71, 8
per carer, to 24), and `junior` (72-143, 12 per carer, to 36).
Age is exact whole calendar months on the session date, checked
against the programme bounds (`age_out_of_bounds`) and the room's
band (`age_band_mismatch`). Programmes are `half_day` (60-300
minutes) or `full_day` (360-720), with the session window in
minutes after midnight; enrolling snapshots price, window, and
late rate. The second live child of one guardian on one day earns
10 percent off and the third 15, rounded half up to exact cents.
A full room refuses with `room_full`; cancellation is free at
least a day ahead and keeps half on the session day, fee plus
refund always equalling the total.

Rooms start `closed`. `open` is earned: carers signed in that day
must ratio-cover the day's enrolled children with a lead among
them (`ratio_not_met`), and a room with children present cannot
close or enter maintenance (`room_occupied`). Carers are
member-linked: every carer holds `first_aid` valid on the duty
date and a lead also `advanced_medical` (`carer_not_qualified`),
nobody is present in two rooms at once (`carer_double_booked`),
and signing out is refused while it would leave present children
below ratio or without a lead. Check-in re-gates on the same
cover, so a child enrolled after opening cannot break the ratio.

Check-out releases a child only to the guardian or an active
authorised pickup (`pickup_not_authorised`); removing a pickup
bites at once. Minutes present are exact, and every started 15
minutes past the snapshotted session end settles at the
snapshotted late rate. Incident kinds: `incident`, `illness`,
`injury`, `behaviour`, `other`, with severities `minor`,
`moderate`, `serious`, `critical`; parent notification is its own
audited step, and unnotified entries keep the summary and the
incident list answering negative until marked.
## Spa and wellness centre

| Command | Purpose |
|---|---|
| `spa room-add CODE --name N --zone Z --kind K --capacity N [--notes T]` | Register a room; starts closed |
| `spa room-list [--kind K] [--zone Z] [--status S] [--search T]` | Rooms with booking, minute, and water-check counts |
| `spa room-update CODE [--name N] [--capacity N] [--status S] [--reason T] [--at T] [--notes T]` | Open (pool earned by water check), close, maintain, retire |
| `spa treatment-add CODE --name N --kind K --duration-minutes N --price-cents N --qualification Q [--contraindications a,b] [--notes T]` | Register a treatment; price is exact cents per guest |
| `spa treatment-list [--kind K] [--qualification Q] [--status S] [--search T]` | Treatments with booking, revenue, and package counts |
| `spa treatment-update CODE [--name N] [--duration-minutes N] [--price-cents N] [--qualification Q] [--contraindications a,b] [--status S] [--notes T]` | Reprice, retime, requalify, or retire; kind is identity |
| `spa therapist-add CODE --member M [--qualifications a,b] [--turnaround-minutes N] [--notes T]` | Link a member as therapist with a turnaround buffer |
| `spa therapist-list [--status S] [--qualification Q] [--search T]` | Therapists with shift, booking, and minute counts |
| `spa therapist-update CODE [--qualifications a,b] [--turnaround-minutes N] [--status S] [--notes T]` | Requalify, retune buffer, leave, return, or retire |
| `spa shift-add CODE --therapist T --starts-at T --ends-at T [--notes T]` | Schedule a shift window; overlaps refused, touching fine |
| `spa shift-list [--therapist T] [--from-on D] [--to-on D]` | Shift windows with booking counts |
| `spa booking-add CODE --treatment T --room R --therapist T --guest N --starts-at T [--party-size N] [--conditions a,b] [--member-discount] [--package P] [--contact T] [--notes T]` | Book a guest; qualified therapist, buffer, exact money |
| `spa booking-list [--therapist T] [--room R] [--treatment T] [--status S] [--from-on D] [--to-on D] [--search T]` | Bookings with exact money and guest no-show history |
| `spa booking-show CODE` | One booking with its add-on lines |
| `spa booking-status CODE STATUS [--reason T] [--at T]` | Confirm (earned), complete, cancel on tier, or no-show |
| `spa package-add CODE --guest N --sessions-total N --price-cents N --expires-on D [--treatment T] [--purchased-on D] [--notes T]` | Sell a session package with exact expiry |
| `spa package-list [--status S] [--guest N] [--from-on D] [--to-on D] [--search T]` | Packages with exact sessions used and remaining |
| `spa package-cancel CODE [--reason T]` | Cancel a package terminally, reason required |
| `spa addon-add --booking B --name N [--kind K] [--quantity N] [--unit-price-cents N] [--notes T]` | Ring a retail add-on onto a live booking, exact cents |
| `spa water-check-add --room R --chlorine-x10 N --ph-x10 N [--temperature-x10 N] [--at T] [--notes T]` | Record pool chemistry in tenths; out of range closes it |
| `spa water-check-list [--room R] [--out-of-range-only] [--from-on D] [--to-on D]` | Water checks; `--out-of-range-only` exits 1 when any |
| `spa summary [--as-of D]` | Day counts, revenue, pools, packages; exits 1 on problems |
| `spa revenue [--by treatment\|therapist\|room\|day] [--from-on D] [--to-on D]` | Booking revenue with refunds and fees shown; exits 1 on any refund |
| `spa utilisation [--from-on D] [--to-on D]` | Booked minutes vs room/shift capacity; exits 1 on maintenance |
| `spa quality [--from-on D] [--to-on D]` | Pool chemistry averages, unchecked pools; exits 1 on problems |

Room kinds: `treatment`, `couples`, `sauna`, `pool`, `hydro`,
`relaxation`, in `wet`, `dry`, `quiet`, `thermal`, or `garden`
zones, with exact guest capacity. Rooms start `closed`;
maintenance returns through `closed`, and retiring is terminal.
Opening a pool is earned: the latest water check on the day
must be in range (`pool_water_check_missing`,
`pool_water_out_of_range`). Treatment kinds: `massage`,
`facial`, `body`, `hydro`, `manicure`, `pedicure`, `ritual`,
each with exact duration minutes, exact-cent price, one
required therapist qualification (`massage`, `facial`,
`hydrotherapy`, `nail`, `body_wrap`, `aromatherapy`,
`physiotherapy`), and contraindications a guest must not attest
(`contraindication_present`). Hydro treatments need a pool or
hydro room (`room_kind_mismatch`).

A therapist is one active member with qualifications and an
exact turnaround buffer in minutes (default 15) that stays
occupied after every treatment. Shifts hold at most 960
minutes and never overlap for one therapist (`shift_overlap`).
A booking snapshots duration, price, and buffer; confirmation
is earned -- therapist active and qualified
(`therapist_not_active`, `therapist_not_qualified`), on shift
for treatment plus buffer (`therapist_not_on_shift`), room
open with pool chemistry in range that day, and no overlapping
booking for therapist or room inside the buffer (`spa_overlap`;
a start exactly at the previous buffered end is fine). Money
is exact integer cents: gross is price times party size, the
member discount is 10 percent rounded half up, a redeemed
package session covers the whole gross for one guest, and
retail add-ons add quantity times unit price on top. Guest
cancellation tiers by whole hours before the start: free at
48 or more, 25 percent kept from 24, 50 percent inside the
last day, refused at or after the start
(`cancellation_after_start`); fee plus refund always equals
the total. A no-show keeps 75 percent. A redeemed package
session returns only when cancelling at least 24 hours ahead;
inside that window and on a no-show it is forfeited. Packages
redeem only for their guest, their treatment scope, before
expiry on the booking date, and with sessions remaining
(`package_guest_mismatch`, `package_treatment_mismatch`,
`package_expired`, `package_exhausted`).

Water chemistry is exact integer tenths: chlorine 10 to 30
(1.0 to 3.0 mg/L) and pH 72 to 78 (7.2 to 7.8), both
inclusive, keep a pool open. An out-of-range check closes an
open pool in the same transaction; an in-range check never
opens one by itself. Utilisation divides booked minutes by
720 operating minutes per room-day and by exact shift minutes
per therapist, in tenths of a percent.

## Lodging

| Command | Purpose |
|---|---|
| `lodge property-add CODE --name N --kind K [--notes T]` | Register a property; starts open |
| `lodge property-list [--kind K] [--status S] [--search T]` | Properties with room and reservation counts |
| `lodge property-update CODE [--name N] [--status S] [--reason T] [--notes T]` | Close, maintain, reopen, or retire a property |
| `lodge room-type-add CODE --property P --name N --capacity N --base-rate-cents N --bed-kind K [--notes T]` | Register a room type; base rate is exact cents per night |
| `lodge room-type-list [--property P] [--bed-kind K] [--status S] [--search T]` | Room types with room, season, and booking counts |
| `lodge room-type-update CODE [--name N] [--capacity N] [--base-rate-cents N] [--status S] [--reason T] [--notes T]` | Resize, reprice, or retire; sold stays keep their rates |
| `lodge room-add CODE --property P --room-type T --floor N [--features a,b] [--notes T]` | Register a room; starts dirty |
| `lodge room-list [--property P] [--room-type T] [--status S] [--floor N] [--search T]` | Rooms with task and stay counts |
| `lodge room-update CODE [--floor N] [--features a,b] [--status S] [--reason T] [--notes T]` | Dirty, maintain, shelve, or retire; ready is earned |
| `lodge season-add CODE --room-type T --name N --starts-on D --ends-on D --multiplier-bps N [--notes T]` | Rate season at exact basis points; overlaps refused |
| `lodge season-list [--room-type T] [--from-on D] [--to-on D]` | Rate seasons overlapping a window |
| `lodge reservation-add CODE --room-type T --guest N --check-in-on D --check-out-on D [--party-size N] [--deposit-cents N] [--deposit-method M] [--contact T] [--notes T]` | Hold a stay; nightly rates and deposit snapshotted |
| `lodge reservation-list [--property P] [--room-type T] [--status S] [--from-on D] [--to-on D] [--search T]` | Reservations with folio totals |
| `lodge reservation-show CODE` | One reservation with folio charges and payments |
| `lodge reservation-status CODE STATUS [--reason T] [--at T]` | Confirm (earned), cancel on tier, or no-show |
| `lodge reservation-checkin CODE --room R [--at T]` | Assign an inspected-ready room; early fee exact |
| `lodge reservation-checkout CODE [--at T]` | Late fee, dirty room, turnover task raised |
| `lodge housekeeping-add CODE --room R --kind K [--due-on D] [--priority P] [--assigned N] [--estimated-minutes N] [--reservation R] [--notes T]` | Raise a cleaning task for a room |
| `lodge housekeeping-list [--room R] [--kind K] [--status S] [--priority P] [--assigned N] [--from-on D] [--to-on D] [--overdue-only] [--as-of D]` | Tasks; `--overdue-only` exits 1 when any |
| `lodge housekeeping-status CODE STATUS [--reason T] [--at T] [--actual-minutes N] [--assigned N]` | Start, clean, inspect (earned), fail, or cancel |
| `lodge charge-add --reservation R [--kind K] --description T [--quantity N] --unit-cents N [--notes T]` | Ring a folio charge onto a live stay, exact cents |
| `lodge payment-add --reservation R --method M --amount-cents N [--reference T] [--notes T]` | Record deposit or folio money, exact cents |
| `lodge summary [--as-of D]` | Day counts, rooms, tasks, deposits; exits 1 on problems |
| `lodge occupancy [--from-on D] [--to-on D]` | Room-nights sold vs available per type; exits 1 when sold out |
| `lodge revenue [--by property\|room_type\|day] [--from-on D] [--to-on D]` | Revenue with fees and refunds shown; exits 1 on any refund |
| `lodge housekeeping-report [--from-on D] [--to-on D] [--as-of D]` | Task load, minutes, overdue; exits 1 on problems |

Property kinds: `hotel`, `lodge`, `chalet`, `hostel`,
`apartment`. A room type carries an exact guest capacity, a
base rate in exact cents per night, and a bed kind; a physical
room belongs to one property and one of its room types, with a
floor and a feature set (`ensuite`, `balcony`, `fireplace`,
`kitchenette`, `accessible`, `ski_storage`, `lake_view`,
`mountain_view`, `bathtub`, `workspace`). Rooms start `dirty`;
`ready` is earned only by a cleaned housekeeping task passing
inspection (`room_ready_earned` refuses the manual move) and
`occupied` only by check-in (`room_occupied_earned`).

A rate season multiplies the base rate by exact basis points
over an inclusive date range -- 15,000 bps is one and a half
times -- and seasons for one room type never overlap
(`season_overlap`), so each night prices unambiguously: 9,999
cents at 15,000 bps is 14,999 that night. A reservation
snapshots its nightly rates, room total, and deposit due (25
percent of the total, half up), and starts `held`;
`confirmed` is earned only with the deposit rule met
(`deposit_not_met`), the property open, the room type active,
and a physical room free on every night
(`room_type_sold_out`). Cancellation tiers by whole days
before check-in: free at seven or more, 25 percent from
three, 50 percent at two, 75 percent the day before, refused
on or after the check-in date (`cancellation_after_checkin`);
the fee settles against the deposit held, leaving an exact
refund or balance due. A no-show keeps the whole first night.

Check-in assigns one inspected-ready room of the reserved type
(`room_not_ready`, `room_overlap`, `room_assignment_mismatch`);
arriving before 15:00 on the check-in date rings an early fee
of 50, 25, or 10 percent of the first night by arrival hour.
Check-out after 11:00 rings a late fee of 10, 25, 50, or 100
percent of the last night by minutes late, plus a whole
last-night rate per further day, dirties the room, and raises
its turnover task in the same transaction. Folio charges and
payments are exact cents; pre-arrival payments are deposit
money, and the folio is `settled` only as an earned state --
stay over and balance exactly zero.
## Weddings and banquets

| Command | Purpose |
|---|---|
| `banquet space-add CODE --name N --kind K --seated-capacity N --standing-capacity N --theatre-capacity N --cabaret-capacity N --rental-cents N [--notes T]` | Register a space; starts closed |
| `banquet space-list [--kind K] [--status S] [--layout L] [--min-capacity N] [--search T]` | Spaces with booking and guest counts |
| `banquet space-update CODE [--name N] [--seated-capacity N] [--standing-capacity N] [--theatre-capacity N] [--cabaret-capacity N] [--rental-cents N] [--status S] [--reason T] [--notes T]` | Resize, reprice, open, close, maintain, retire |
| `banquet package-add CODE --name N --kind K --per-head-cents N --minimum-guests N [--inclusions a,b] [--notes T]` | Register a package; price is exact cents per head |
| `banquet package-list [--kind K] [--status S] [--inclusion I] [--search T]` | Packages with booking, guest, booked-cent counts |
| `banquet package-update CODE [--name N] [--per-head-cents N] [--minimum-guests N] [--inclusions a,b] [--status S] [--notes T]` | Reprice, reminimum, or retire; kind is identity |
| `banquet coordinator-add CODE --member M [--specialties a,b] [--notes T]` | Link a member as coordinator |
| `banquet coordinator-list [--status S] [--specialty S] [--search T]` | Coordinators with booking and milestone counts |
| `banquet coordinator-update CODE [--specialties a,b] [--status S] [--notes T]` | Respecialise, leave, return, or retire |
| `banquet booking-add CODE --space S --package P --client N --starts-at T --ends-at T [--kind K] [--layout L] [--guests N] [--coordinator C] [--contact T] [--notes T]` | Enquire; snapshots rental and per-head price |
| `banquet booking-list [--space S] [--package P] [--coordinator C] [--status S] [--kind K] [--from-on D] [--to-on D] [--search T]` | Bookings with exact money, paid, balance |
| `banquet booking-show CODE` | One booking: schedule, payments, menu, tastings, vendors, timeline, staffing, invoice |
| `banquet booking-update CODE [--guests N] [--layout L] [--coordinator C] [--starts-at T] [--ends-at T] [--contact T] [--notes T]` | Resize, relayout, reassign, reschedule; money re-derives |
| `banquet booking-status CODE STATUS [--reason T] [--at T]` | Confirm (earned), complete, or cancel on tier |
| `banquet deposit-add --booking B --amount-cents N [--kind K] [--method M] [--paid-on D] [--notes T]` | Record a payment; never past the balance |
| `banquet menu-add --booking B --course C --name N --per-head-cents N [--notes T]` | Per-head menu upgrade on a live booking |
| `banquet tasting-add --booking B --scheduled-on D --attendees N [--fee-cents N] [--outcome O] [--notes T]` | Menu tasting before the event day |
| `banquet vendor-add --booking B --kind K --name N --fee-cents N [--status S] [--contact T] [--notes T]` | Coordinate a vendor at an exact fee |
| `banquet milestone-add CODE --booking B --kind K --title T --due-on D [--notes T]` | Dated timeline step, due by the event day |
| `banquet milestone-complete CODE [--at T] [--notes T]` | Record a timeline step done |
| `banquet staffing-set --booking B --servers N --bartenders N --chefs N [--notes T]` | Roster staff against exact ratios |
| `banquet invoice-settle CODE [--at T]` | Settle a completed invoice paid in full |
| `banquet summary [--as-of D]` | Day counts, pipeline, overdue steps; exits 1 on problems |
| `banquet revenue [--by space\|package\|kind\|month] [--from-on D] [--to-on D]` | Booking revenue with refunds and fees; exits 1 on any refund |
| `banquet pipeline [--from-on D] [--to-on D] [--as-of D]` | Live bookings, balances, blocking gaps; exits 1 on problems |

Space kinds: `ballroom`, `lodge`, `terrace`, `barn`, `garden`,
`pavilion`, each with an exact guest capacity per layout
(`seated`, `standing`, `theatre`, `cabaret`) and an exact-cent
rental. Spaces start `closed`; maintenance returns through
`closed`, retiring is terminal, and a layout capacity never
shrinks below live bookings in that layout
(`capacity_below_bookings`). Packages carry an exact-cent
per-head price, a minimum guest count (`below_minimum_guests`),
and inclusions (`ceremony`, `catering`, `bar`, `cake`,
`flowers`, `music`, `rentals`, `lighting`, `coordinator`,
`tasting`); retiring is terminal (`package_retired`).

A coordinator is one active member with specialties
(`weddings`, `corporate`, `ceremony`, `catering`, `vendors`,
`timeline`). A booking snapshots rental, per-head price, and
minimum; its total is rental plus per-head times guests plus
per-head menu upgrades times guests, and the deposit schedule
splits it 25/50/25 exact cents due at booking, 90 days
before, and 14 days before the event. An enquiry holds its
space and coordinator: overlaps refuse (`banquet_overlap`), a
start exactly at the previous end is fine. Confirmation is
earned -- first deposit tranche paid (`deposit_shortfall`),
coordinator assigned and active (`coordinator_missing`,
`coordinator_not_active`), staffing at ratio, one server per
15 guests, one bartender per 50, one chef per 75
(`staffing_shortfall`), space open and holding the layout
(`space_not_open`, `capacity_exceeded`), package active.
Cancellation tiers by whole days of notice: 10 percent kept
from 180 days, 25 from 90, 50 from 30, 75 inside the last
month, refused at or after the start
(`cancellation_after_start`); the refund is what was paid
beyond the fee. Payments never exceed the balance
(`payment_exceeds_balance`). The final invoice settles only
when the event completed and payments equal the total to the
cent (`invoice_not_completed`, `invoice_balance_outstanding`).
## Loyalty and membership programme

| Command | Purpose |
|---|---|
| `loyalty tier-add CODE --name N --threshold-points N --earn-multiplier-bps N [--benefits a,b] [--notes T]` | Register a tier rung: exact threshold, multiplier, benefits |
| `loyalty tier-list [--status S] [--search T] [--as-of D]` | Tiers by threshold with derived member counts |
| `loyalty tier-update CODE [--name N] [--threshold-points N] [--earn-multiplier-bps N] [--benefits a,b] [--status S] [--reason T] [--notes T]` | Correct a tier or retire it terminally |
| `loyalty member-add CODE --name N [--email T] [--pass P] [--enrolled-on D] [--notes T]` | Enrol a member account, optionally linking a pass |
| `loyalty member-list [--status S] [--tier T] [--search T] [--as-of D]` | Accounts with derived tier and balance |
| `loyalty member-show CODE [--as-of D]` | One account: derived tier, balance, downgrade projection |
| `loyalty member-update CODE [--name N] [--email T] [--status S] [--reason T] [--as-of D] [--notes T]` | Correct, suspend, reactivate, or close an account |
| `loyalty member-link-pass CODE [--pass P] [--clear]` | Link one active ticket pass, or clear the link |
| `loyalty reward-add CODE --name N --kind K --points-cost N --value-cents N [--min-tier T] [--notes T]` | Catalogue a reward: points cost, cent value, tier gate |
| `loyalty reward-list [--kind K] [--status S] [--search T]` | Rewards with redemption totals and cents per point |
| `loyalty reward-update CODE [--name N] [--points-cost N] [--value-cents N] [--min-tier T] [--clear-min-tier] [--status S] [--reason T] [--notes T]` | Reprice, re-gate, or retire a reward |
| `loyalty campaign-add CODE --name N --multiplier-bps N --starts-on D --ends-on D [--source K] [--notes T]` | Bonus window: multiplier bps over exact dates |
| `loyalty campaign-list [--status S] [--source K] [--from-on D] [--to-on D]` | Campaigns with earn and member totals |
| `loyalty campaign-update CODE [--name N] [--multiplier-bps N] [--starts-on D] [--ends-on D] [--source K] [--clear-source] [--status S] [--reason T] [--notes T]` | Retune a window or cancel a campaign |
| `loyalty earn-add CODE --member M --source K [--spend-cents N] [--base-points N] [--earned-on D] [--expiry-months N] [--reference T] [--notes T]` | Post an earn lot: spend or base points, exact expiry |
| `loyalty earn-list [--member M] [--source K] [--status S] [--from-on D] [--to-on D] [--as-of D]` | Earn lots with remaining points and expiry |
| `loyalty earn-void CODE [--reason T]` | Void an unredeemed earn lot, reason required |
| `loyalty redeem-add CODE --member M --reward R [--redeemed-on D] [--notes T]` | Redeem a reward FIFO from unexpired lots |
| `loyalty redeem-list [--member M] [--reward R] [--status S] [--from-on D] [--to-on D]` | Redemptions with their FIFO allocations |
| `loyalty redeem-cancel CODE [--reason T]` | Cancel a redemption, restoring its lots |
| `loyalty statement CODE [--from-on D] [--to-on D]` | One member statement: opening to closing, exact |
| `loyalty summary [--as-of D]` | Programme counts, points, liability; exits 1 on problems |
| `loyalty tier-report [--as-of D]` | Members per derived tier, downgrade risk; exits 1 |
| `loyalty liability [--as-of D] [--point-value-cents N]` | Points outstanding times cent value; exits 1 on problems |
| `loyalty expiry-report [--as-of D] [--within-days N]` | Lots expiring inside a window; exits 1 when any |

Points are exact integers, money exact integer cents, and
multipliers exact basis points (10,000 bps is 1.0x). A tier
is a rung with an exact threshold and benefit set
(`priority_booking`, `guest_pass`, `free_rental`,
`lounge_access`, `lesson_discount`, `retail_discount`,
`early_lifts`, `birthday_bonus`); two active tiers never
share a threshold (`tier_threshold_taken`) and retiring is
terminal. A member's tier is derived, never set: it is the
highest active tier whose threshold the member's rolling
twelve-month earn activity meets on the as-of date, voided
earns excluded, redeemed and expired lots still counting as
activity. When the window rolls past old earns the tier
downgrades at once, with no grace period; `member-show` and
`tier-report` project the downgrade ninety days ahead.
Enrolment may link one ticket pass, which must exist, be
active, and belong to no other account (`pass_not_found`,
`pass_not_active`, `pass_already_linked`). Suspended accounts
neither earn nor redeem; closing is refused while unexpired
points remain (`member_has_balance`).

Spend sources (`lift_ticket`, `rental`, `lesson`, `dining`,
`retail`, `spa`, `lodging`, `other_spend`) earn one base
point per 100 cents; bonus sources (`referral`, `birthday`,
`survey`, `check_in`, `goodwill`) earn stated base points.
The derived tier multiplier at the earn date and the best
campaign covering the date and source apply together with a
single half-up rounding, snapshotted on the lot; campaigns
never stack and a cancelled campaign applies to nothing,
even backdated earns. Lots expire a stated number of
calendar months after earning (default 24), valid through
the day before the same date that many months on. Voiding a
lot is terminal and refused once a completed redemption took
its points (`earn_already_redeemed`).

Redemption is earned only with sufficient unexpired balance:
lots are consumed earliest-expiry first, every allocation is
recorded, partial redemption never happens
(`insufficient_points`), and the balance never goes negative.
A reward may gate on a minimum tier, whose threshold is
snapshotted at catalogue time (`reward_tier_required`).
Cancelling a redemption restores its lots, though a lot that
expired meanwhile stays expired. Statements reconcile
opening to closing through earn, redemption, and expiry
entries. Liability is points outstanding times the stated
cent value per point (default one), split by derived tier.
Summary, tier, liability, and expiry reports exit 1 on
points expiring inside thirty days, suspended or closed
balances, projected downgrades, or lots found expiring.

## Commerce reports

| Command | Purpose |
|---|---|
| `commerce reconciliation [--from-on D] [--to-on D] [--area A]` | Stated, refunded, other, and net cents per trading area; exits 1 on a negative-net area |
| `commerce refund-ageing [--as-of D] [--area A]` | Refunds aged 0-7/8-30/31-90/91+ days since paid back; exits 1 past 90 |
| `commerce discount-leakage [--from-on D] [--to-on D] [--threshold-bps N]` | Discounts/comps in bps of undiscounted base; exits 1 over threshold |
| `commerce cancellation [--from-on D] [--to-on D] [--threshold-bps N]` | Cancellations/no-shows, fees kept, refunds by service cohort; exits 1 over threshold |
| `commerce payment-mix [--from-on D] [--to-on D] [--cash-threshold-bps N]` | Recorded payments by method/area; exits 1 when cash share passes threshold |
| `commerce daily-series [--from-on D] [--to-on D]` | Net cents per day per area, weekend split; exits 1 on negative days |
| `commerce lodge-yield --from-on D --to-on D` | Occupancy, ADR, RevPAR per property, stays clipped; exits 1 if oversold |
| `commerce banquet-conversion [--by kind|space|package] [--from-on D] [--to-on D]` | Pipeline conversion, enquiry share, deposit coverage; exits 1 |
| `commerce loyalty-movement --from-on D --to-on D [--point-value-cents N]` | Liability opening→closing, breakage, redemption rate; exits 1 on near expiry |
| `commerce spa-yield --from-on D --to-on D` | Therapist utilisation, net per shift/booked hour; exits 1 if overbooked |
| `commerce tour-yield --from-on D --to-on D` | Load, empty-seat value, net per seat/guest; exits 1 if overfull |
| `commerce parking-yield --from-on D --to-on D` | Net per space-day, overstay share, average stay; exits 1 on negative lots |
| `commerce dining-yield --from-on D --to-on D` | Revenue per seat-day/cover, comp/waste/tip bps, no-show rate; exits 1 |
| `commerce retail-stock-cover --from-on D --to-on D` | Weeks of cover, dead stock at cost, margin/return bps; exits 1 past a year |
| `commerce ticket-yield [--by channel|product] [--from-on D] [--to-on D]` | Discount/commission/refund bps, net per sale, scan acceptance; exits 1 |
| `commerce event-fill --from-on D --to-on D` | Fill, waitlist, fee collection, check-in rate per event; exits 1 |
| `commerce kids-yield --from-on D --to-on D` | Fill vs room-day capacity, sibling discount, net per place; exits 1 |
| `commerce school-yield --from-on D --to-on D` | Fill, net per student/teaching hour per instructor; exits 1 |
| `commerce rental-yield --from-on D --to-on D` | Utilisation, damage share, net per item-day; exits 1 on overdue out |
| `commerce guest-impact --from-on D --to-on D` | Feedback SLA/satisfaction, lost recovery, group per-head; exits 1 |
| `commerce deposit-exposure [--as-of D]` | Live future bookings, paid, balance, deposit shortfall; exits 1 |
| `commerce receivables-ageing [--as-of D]` | Open ledger balances aged 0-7/8-30/31-90/91+; exits 1 past 90 |
| `commerce unused-value [--as-of D] [--point-value-cents N]` | Loyalty/ticket points, spa sessions, permits unspent; exits 1 near expiry |
| `commerce pipeline [--as-of D] [--months N]` | Booked revenue by service month/area; exits 1 on empty months |
| `commerce lead-time --from-on D --to-on D` | Lead days mean/median/buckets per area; exits 1 on backdated records |
| `commerce summary [--as-of D] [--from-on D] [--to-on D]` | Window net, shortfalls, receivables, pipeline; exits 1 on attention |

Commerce is a read-only lens over the trading areas
(ticketing, retail, dining, lodge, banquet, spa, school,
rentals, tours, parking, events, kids). It owns no tables and
invents no thirteenth revenue definition: each area keeps its
own window basis (sale day, closing day, check-in day, service
day) and its own net, stated beside the basis it used.
Reconciliation rows foot exactly -- stated less refunds plus
`other_cents` equals net -- where `other_cents` is where
commission, cancellation and late fees, and returned deposits
honestly live. Shares and refund rates are exact basis points.

Refund ageing dates each refund on the day it was paid back
(`refunded_on`, `returned_at`, settlement, or cancellation,
per area) and buckets it by age at `--as-of`. Dining comps
and rental damage are not refunds and state zero.

Discount leakage divides each area's discounts (dining comps
count as its discount) by its own undiscounted base over the
reconciliation window. Areas with no discount concept state
zero. `--threshold-bps` defaults to 2000 (twenty percent).

Cancellation cohorts by service date: lost bookings in basis
points of bookings, and fee recovery as fees kept over fees
plus refunds. Ticketing/parking refunds, retail voids, and
event withdrawals are named as what they are in the basis.

Payment mix covers the four ledgers that record a method
(retail, dining, lodge by `created_at`, banquet); areas
without a method ledger are named absent in `coverage`,
never silently folded in. Cash share defaults to a 5000 bps
control threshold.

Daily series states every day in a bounded window (731 days
at most), zero days included, with best/worst day and
weekend-versus-weekday net. Ticketing refunds land on the
refund day here, as the ticket day grouping defines it.

Lodge yield divides by capacity: available room-nights are
non-retired rooms times window days, sold nights clip live
stays to the window, and room revenue prorates per stay.
Both window ends are required wherever days divide.

Banquet conversion is confirmed plus completed over decided
bookings in the event cohort; live enquiries state their
share and deposit coverage separately instead of distorting
the rate. A group mostly still enquiry exits 1.

Loyalty movement foots opening plus earned less redeemed
less expired to closing, to the point, on the loyalty area's
own lot derivation. Voided earns state separately. Breakage
and redemption rates divide by opening plus earned.

Spa yield clips shift minutes to the window and counts
treatment plus turnaround as booked minutes for occupying
bookings; net is total less refund, so no-show fees yield
and cancellations yield nothing.

Tour yield counts live guests against surviving departure
capacity; empty seats price at the stated per-head price.
Cancellation fees yield in net without occupying a seat.

Parking yield divides the area's own by-lot net by capacity
times window days. All-lots permits keep their `ALL` row
with no space denominator rather than being smeared across
lots they may never have visited.

Dining yield divides paid-tab totals by seat-days and
covers; comp, waste, and tip shares state their bases, and
a venue losing over a fifth of reservations to no-shows
exits 1.

Retail stock cover divides units on hand by the window's
weekly selling rate. Dead stock is active products holding
units that sold none in the window, valued at cost.

Ticket yield divides discount by list price and commission
and refunds by paid cents on the sold-on cohort; gate scan
acceptance and duplicates ride in the totals, and any
refusal in the window exits 1.

Event fill divides confirmed entries by stated capacity;
collection is fees paid over fees due with refunds beside
net. A waitlist beside unfilled capacity exits 1.

Kids yield counts each room once per session date a
programme ran in it. Net matches kids revenue (total less
refund plus late fees); sibling discount divides by price.

School yield sums product places over teaching bookings;
cancelled lessons yield their fee without places or
minutes, matching school revenue's net.

Rental yield divides returned periods and totals by
non-retired item-days; late returns can push utilisation
past one hundred percent and the figure says so.

Guest impact judges response and resolution breaches at
the window end, averages scored satisfaction in hundredths,
and states lost-property recovery and group spend per head
beside the feedback that may explain them.

Deposit exposure states lodge and banquet shortfalls
exactly against deposit due and the first tranche; areas
without a payment ledger state totals labelled as such.

Receivables ageing lists each open ledger balance (lodge
folio, banquet invoice, dining tab, retail sale, event fee)
with service day and age; booking totals without payments
are exposure, not receivables.

Unused value prorates spa sessions from package price and
permits over remaining validity; points state at the given
cent value. Value expiring within thirty days exits 1.

Pipeline states live future bookings by service month over
a stated horizon, zero months included. Paid exists only
where a ledger does; empty months in the horizon exit 1.

Lead time is service day less booked day, stated negative
for backdated records rather than clipped. Ticketing leads
sale to validity; events entry to start; the rest creation
to service.

Commerce summary defaults its window to the anchor month
and rolls reconciliation, ageing, exposure, unused value,
loyalty liability, and pipeline attention into one answer.
## Operations analytics

Cross-area quality reports. Rates are exact integers scaled by
100 (`*_x100`, so 9063 means 90.63); a report exits 1 when its
`attention` count is non-zero.

| Command | Purpose |
|---|---|
| `ops lift-downtime-pareto [--from-on D] [--to-on D]` | Ended-hold minutes by reason, ranked, with share and cumulative share; exits 1 when one reason owns at least half the downtime |
| `ops lift-defect-aging [--as-of D]` | Open defects in 0-7/8-30/31-90/91+ day buckets by severity, future-dated named apart; exits 1 when any open defect is older than 30 days |
| `ops lift-check-reliability [--from-on D] [--to-on D]` | Check pass rate, critical failures, and latest result per lift; exits 1 when a latest check failed or a pass rate is under 90% |
| `ops lift-inspection-forecast [--as-of D] [--within-days N]` | Latest-inspection due forecast per lift and kind (overdue/due_7/due_30/due_90/never); exits 1 on overdue, never-inspected, or latest-failed |
| `ops lift-capacity-exposure [--from-on D] [--to-on D]` | Offered and lost rider places (x100) from rated capacity over running/hold minutes; exits 1 when a lift loses at least 10% of scheduled places |
| `ops snow-gun-efficiency [--from-on D] [--to-on D] [--max-litres-per-cm N]` | Litres and kWh per centimetre of snow per gun (x100); exits 1 when a gun exceeds the litres-per-cm ceiling (default 10000) |
| `ops snow-source-endurance [--as-of D] [--lookback-days N]` | Days remaining per source at recent completed-run draw net of refill (x10); exits 1 under three days or below the low-level mark |
| `ops snow-plan-adherence [--from-on D] [--to-on D]` | Average start delay and duration variance (minutes x100) plus water variance per gun; exits 1 when water variance exceeds 25% of plan |
| `ops snow-wetbulb-bands [--from-on D] [--to-on D]` | Runs, water, energy, depth, and litres per cm by wet-bulb band; exits 1 when the warmest band costs at least 1.5x the coldest per cm |
| `ops snow-gun-idle [--as-of D] [--idle-days N]` | Days since each gun's last completed run; exits 1 when a non-maintenance gun is idle at least N days (default 14) or never ran |
| `ops facility-backlog-value [--as-of D]` | Open work orders by priority with estimated cents, blocked, overdue, and unassigned counts; exits 1 on blocked work or overdue urgent work |
| `ops facility-cost-variance [--from-on D] [--to-on D]` | Completed-work estimate versus actual cents and signed variance by category; exits 1 when a category lands over 20% over estimate |
| `ops facility-inspection-forecast [--as-of D] [--within-days N]` | Latest-inspection forecast per facility and kind, uninspected facilities named `never`; exits 1 on overdue, never, or latest-failed |
| `ops asset-warranty-horizon [--as-of D] [--within-days N]` | Warranty expiry forecast (calendar months, clamped) with purchase value at risk; exits 1 when a live asset's warranty already expired |
| `ops procurement-vendor-scorecard [--as-of D]` | Per-vendor promised lead days (x100), fill rate, ordered cents, and overdue orders with max days late; exits 1 on overdue outstanding orders |
| `ops fleet-cost-per-hour-trend [--from-on D] [--to-on D]` | Monthly fuel plus labour cents per engine-hour span (x100) with change versus the previous month; exits 1 on a rise over 25% |
| `ops fleet-fuel-anomalies [--from-on D] [--to-on D]` | Fill-to-fill litres per 100 km (x100) against each vehicle's median segment; exits 1 on segments over 1.5x the median |
| `ops fleet-work-backlog [--as-of D]` | Open fleet work orders by priority with oldest age and over-30-day counts; exits 1 on critical orders over a week or any over thirty days |
| `ops fleet-parts-labour-mix [--from-on D] [--to-on D]` | Parts and labour cents, labour share, and implied labour rate per vehicle; exits 1 when labour is at least 85% of a vehicle's spend |
| `ops fleet-maintenance-forecast [--as-of D] [--within-days N]` | Scheduled maintenance forecast by due date and remaining kilometres; exits 1 when any record is overdue by either measure |
| `ops cert-expiry-forecast [--as-of D] [--within-days N]` | Latest credential per member/kind forecast with valid holders and sole-holder risk per kind; exits 1 on expired credentials or sole-holder risks |
| `ops shift-fill-rate [--from-on D] [--to-on D]` | Assigned seats versus summed minimum staff by zone with fill rate; exits 1 when any live shift starts below minimum |
| `ops member-hours-equity [--from-on D] [--to-on D]` | Confirmed/completed shift minutes and share per active member with max/min ratio; exits 1 when one member carries over 40% or the ratio reaches 3:1 |
| `ops training-throughput [--from-on D] [--to-on D]` | Sessions, capacity, enrolled/attended/absent, attendance rate, seat use, and average score by certification kind; exits 1 under 70% attendance |
| `ops schedule-plan-risk [--as-of D]` | Filled/unfilled seats by plan and role, force-approved plans named; exits 1 on unfilled seats in approved or starting-within-7-days plans |
| `ops k9-training-consistency [--as-of D] [--days N]` | Sessions, minutes versus the 180-minute weekly pro-rata target, pass rate, and recency per dog; exits 1 when an operational dog is under target |
| `ops radio-channel-health [--as-of D] [--stale-hours N]` | Clear rate, weak/unreachable checks, latest result, and emergency traffic per channel; exits 1 when an active channel is unreachable or stale |
| `ops volunteer-retention [--as-of D] [--quiet-days N]` | Lifetime minutes, last worked, quiet days, and onboarding completeness per volunteer with median active minutes; exits 1 on quiet or incompletely onboarded active volunteers |
| `ops mutual-aid-lead-times [--as-of D]` | Requests, people, average lead minutes (x100), completed/declined/open, and overdue-open by agency; exits 1 on open requests past needed-by |
| `ops evacuation-performance [--from-on D] [--to-on D]` | Duration, minutes per chair, and evacuees per chair (x100) per event with plan capacity; exits 1 on in-progress events a day old or more |
