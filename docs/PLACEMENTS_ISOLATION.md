# Placements: isolation

Phase 7 of `docs/PLACEMENTS.md` (section 12, the isolation list). Each rule below is proven by one test class in
`backend/placements/tests/test_isolation.py`, named after the rule, on the fixture in
`backend/placements/tests/fixtures.py`: the people and the ordinary data (a daily programme with a verified and an
awaiting day, an open opportunity, an admin, an observer, the institution's members, the host, two listed workers,
one unlisted worker, the placement programme with no activity), and then the full placement activity built through
the same API calls the apps make (a running placement; seat A with three verified days, one recorded day, one excused
and three unexcused absences, a pending termination request and an approved extension; seat B with a recorded day
whose pay fell late, paused the seat, was declared and then reported short).

## What a placement item is

A generated day (`JobListing.placement_seat` set) with its application, assignment, attendance, completion, wage and
declarations; a dispute on such a day; a notification or an audit event about any of them or about a placement
model (`Placement`, `PlacementSeat`, `PlacementAbsence`, `TerminationRequest`, `PeriodPay`, `PayExtensionRequest`,
the qualification records).

## The client header

A client that understands placement items says so with the request header `X-Wathb-Placements: 1`
(`placements.client.knows_placements`). The phase 8 apps will send it. Without it, and always while
`PLACEMENTS_ENABLED` is off, the existing lists leave placement items out: `assignments/`, `wages/`, `disputes/`,
`notifications/`, the admin's `disputes/stale-wages/`, `workers/{id}/payable-assignments/`, `reconciliation/` and
`audit-log/`. Detail routes by id keep working: the app cannot learn such an id without the lists. The two keys the
assignment JSON gains while the setting is on (`placement_seat_id`, `completion_label`) and the `placements` objects
of `app/config/` and `app/rules/` are additive and optional, never required.

## The rules and their tests

| Rule | Test class | What it proves |
|---|---|---|
| 1. A worker not on the list cannot see or open a placement | `UnlistedWorkerCannotSeeAPlacement` | Not in any list, 404 by direct id on the placement, its seats, days, absences, requests, period pays and extension requests; nothing of it in the worker's feed, applications, assignments, wages, disputes or notifications; a listed worker sees only their own seat, pays and requests. |
| 2. Generated days appear in no browse or search list | `GeneratedDaysAppearInNoBrowseList` | The worker feed and search, the business lists, the admin job lists, the admin lists of a business's jobs, the pilot summary and its export, the reconciliation and its export, the stale and unpaid wage lists, the observer's records and page, an observer scoped to the host (nobody enters its scope through a generated day). |
| 3. Wathb Fund balances and programme balances never mix | `FundAndProgrammeBalancesNeverMix` | A placement programme cannot be on the Fund path or on «وَثْب يدفع عنكم» by model validation, by the admin API (create and edit) or by the admin form's editing service; after a full cycle no Fund week, daily payment, absence, reminder or reserved payout references the programme or a generated day; the Fund's category notice ignores generated applications. |
| 4. Public pages, donor pages, observer metrics and campaign figures are unchanged | `PublicFiguresUnchangedByPlacementData` | Every figure site (below) gives the same value before and after the full placement activity, with the setting on and off. |
| 5. With the setting off, existing responses are byte-identical | `SettingOffResponsesAreByteIdentical` | With placement rows in the database and the setting off, the worker, business, admin, observer and org API responses (and the institution's web dashboard, day log, report and CSV) are byte for byte what they were before the rows existed. The admin audit log is compared as a set of rows: it grows with the lazy steps the first pass's own requests run, and no row it gains is a placement event. |
| 6. A client that does not know placements keeps working | `UnawareClientNeverReceivesPlacementItems` | With the setting on and no header, every released endpoint in `released_endpoints.py` that the worker, business and admin personas can call returns no generated id, no placement model name, no status value outside today's lists and no key beyond the additive ones; with the header, the generated days appear. |
| 7. Figures walk | `FiguresWalk` | Every module outside the institution's own pages that queries assignments, wages, listings or applications is either a proven figure site or excluded in the test with a written reason; a new module fails the test. |

Figure sites (`figure_sites` in the test): the pilot summary (admin API, ops page, export); the observer summary and
record lists; the app rules; the fund pools, campaigns and check preview (admin fund API); the daily programme's
summary (admin API and `programmes.summary`); the business profile. Excluded with a reason: the Fund's daily payments
and reserved wage balance (a placement programme cannot be one of those programmes), the admin's one-record lookups,
the reconciliation and payable lists (work lists, placement rows only for an aware client), the per-day reminders,
deletion and merge guards, account deletion, test data, and the ops overview's open-dispute count (the admin's own
work queue, which must include the placement disputes the admin settles).

## How the released versions' endpoints were determined

`backend/placements/tests/released_endpoints.py` lists every string literal shaped like a path under `/api/v1/` in
the Android sources (`android/`, versionCode 11, versionName 1.2.0) and the iPhone sources (`ios/Wathb`), read on
main at the start of phase 7, with path parameters replaced by `X`: 168 paths, the same on both platforms except
`notifications/devices/`, which only Android calls. Neither app calls the institution API (`/api/v1/org/`) or any
`/api/v1/placements/` route. Rule 6 exercises every released endpoint that can list or count days, wages,
applications or disputes (`MUST_EXERCISE` in the test); the others take an id the app can only learn from those
lists, are writes, or carry no day at all.

## Leaks found and fixed

Each was caught by the named test before the fix; none needs a migration.

| Leak | Caught by | Fix |
|---|---|---|
| Observer metrics counted generated days in tasks, wages, declarations and disputes, and a worker entered an observer's business scope through a generated day | rule 4, rule 2 | `observers/metrics.py`: every record set leaves generated days out. |
| The observer page counted generated days in each business's jobs and each worker's tasks | rule 5 | `observers/views.py`: the per-row counts are filtered. |
| The pilot summary counted generated days in applications, assignments, wages and disputes (only published jobs were excluded in phase 2) | rule 4, rule 7 | `reporting/views.py`: every count leaves generated days out. |
| The admin category list counted generated days in a category's usage | rule 5 | `jobs/categories.py`: generated days excluded; a placement counts as an opportunity while the setting is on. |
| The institution's businesses view showed, with the setting off, a host's category and open disputes that came from generated days | rule 5 | `programmes/org_api.py`: both queries are gated by the setting. |
| The ledger counted generated days as programme days with the setting off, so the org summary, days, statements and the web pages changed | rule 5 | `programmes/ledger.py`: with the setting off, `days()` leaves generated days out. |
| The Fund's weekly category notice treated a generated day's application as an application in the category | rule 3 | `fund/weekly.py`: generated applications excluded. |
| A placement programme could be set to «وَثْب يدفع عنكم», which pays wages day by day and contradicts period pay | rule 3 | `programmes/models.py`: `Programme.clean` refuses it (model, admin API and admin form all run it). |
| The lists the released apps call returned generated days, their wages, disputes, notifications and audit events | rule 6, rule 5 | `placements/client.py` and one line in each list view (assignments, wages, stale wages, disputes, notifications, audit log, payable assignments, reconciliation): placement items only for a client that sends the header. |

## Not isolated on purpose

- The ops panel (Wathb's own web admin) keeps every record, placement rows included: the admin settles placement
  disputes and follows up placement wages there until the admin app knows placements.
- The institution's own pages and API show their programme's placement activity while the setting is on; that is
  what phase 6 built. With the setting off they show none of it.
