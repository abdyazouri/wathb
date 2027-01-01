# Placements: long work opportunities inside institution programmes

Status: specification, approved rules, nothing built yet. Written 30 December 2026 against `main` at `56dda7de`.
Rules source: the project note "برامج الخبرات في وثب: المبدأ والمنهجية والتداخل" (approved by the founder the same day).

This document tells an implementer what to build and in which order. Where it names a model or field that
already exists, the name was read from the code. Where it proposes a new one, the name is a proposal: keep the
behaviour, adjust the name to the code's conventions if needed, and say so in the pull request.

## 1. Why

Wathb records day work: one opportunity is one day, the business pays the worker the same day, and the worker
confirms on their own phone that the full wage arrived. Institution programmes for experienced people (engineers,
graduates) run for weeks or months at one host, pay monthly, and choose their own beneficiaries. This feature
lets such a programme run inside Wathb without changing what Wathb is.

## 2. Five rules that nothing here may break

1. The unit is the work day. A two-month placement is still measured and proven day by day.
2. Proof comes from the worker. A day becomes verified only when the worker confirms the wage arrived in full.
3. The work is real, at a real host. Wathb does not create opportunities.
4. Wathb does not choose workers and does not set wages. The institution chooses in its programme.
5. Money does not rest with Wathb unless the institution asks in writing, and each programme has its own balance.

## 3. What must not change

- Every existing flow for ordinary day opportunities: posting, applying, offer, attendance, completion, the
  24-hour auto-confirmation, same-day payment, worker acknowledgement, disputes.
- Existing workers, businesses, programmes, statements, the Wathb Fund and the donor pages.
- Public and campaign figures: they count Wathb Fund days only (section 12).
- The app's name, store pages and main screens. A placement programme is a kind of programme, not a new face.

Everything new is additive and sits behind one setting, `PLACEMENTS_ENABLED` (same pattern as
`WATHB_PAYS_ENABLED` in `yawmiyati/settings/base.py`, default `False`). With the setting off, no new endpoint,
screen, field in API responses, or scheduled job is active, and the test suite passes unchanged.

## 4. Vocabulary

| Term | Meaning | Arabic shown to people |
|---|---|---|
| Placement programme | A `Programme` whose kind is PLACEMENT | برنامج تشغيل ممتد |
| Placement | One long opportunity posted by a host inside such a programme | فرصة عمل ممتدة |
| Seat | One accepted worker in a placement | (not shown) |
| Day | One work day of a seat | يوم عمل |
| Recorded | The day was worked and confirmed by the host; wage not yet paid | مسجَّل |
| Verified | The wage for the day was paid and the worker confirmed it | موثّق |
| Pay period | The span paid in one transfer | فترة الدفع |
| Grace | Days allowed after the period ends before pay is late | مهلة الدفع |
| Extension | A host's request to pay later than the grace | طلب تمديد |
| Host | The `BusinessProfile` that employs the worker | الجهة المستضيفة |

Wording rules for every Arabic string: "تطبيق" never "منصة"; "فرصة عمل" never "وظيفة"; "منشأة" / "الجهة
المستضيفة" never "صاحب عمل"; "عمال اليومية" never "عمالة". No em dash character anywhere, in text, attributes
or comments. All new Arabic strings are listed in the pull request for the founder to approve.

## 5. Programme settings (phase 1)

Add to `programmes.Programme`:

| Field | Type | Default | Notes |
|---|---|---|---|
| `kind` | DAILY / PLACEMENT | DAILY | Set at creation by the Wathb admin. Fixed once the programme has started. |
| `pay_period` | WEEK / MONTH | MONTH | Calendar week (Saturday to Friday, Gaza time) or calendar month. |
| `pay_grace_days` | small int | 3 | Days after the period's last day. |
| `absence_threshold_days` | small int | 3 | Consecutive unexcused absent days that allow a termination request. |
| `daily_hours_cap` | small int, nullable | 8 | Validation on a placement's daily hours. |
| `weekly_hours_cap` | small int, nullable | 45 | Validation on hours times working days. |
| `retention_months` | small int | 3 | How long the institution keeps seeing who stayed after support ends. |

Rules:
- The five placement fields are used only when `kind == PLACEMENT`. They appear on the admin "New programme"
  form (`adminweb/programmes.py`) only then.
- A placement programme must have `eligibility == LIST`. The form enforces it and the model validates it.
- `reference_daily_wage`, `support_per_day`, `support_cap_per_day`, `support_budget`,
  `operating_days_per_week`, `payer`, `worker_visibility`, `mou_signed`, `data_sharing_signed` keep their
  meaning. Support is still owed per verified day at `support_rate`.
- Expose the new settings through the existing app rules (`yawmiyati/app_config_view.py`) so the apps never
  hardcode 3 days or a month.

## 6. Host kind (phase 1)

Add `host_kind` to `accounts.BusinessProfile`: PRIVATE_BUSINESS (default, backfilled for every existing row),
COMPANY, PROFESSIONAL_OFFICE, ASSOCIATION, MUNICIPALITY, PUBLIC_BODY, OTHER. Set by the Wathb admin when
verifying the account, shown in the institution portal's host table. It changes no permission. It exists so the
programme can report where people worked.

## 7. Worker qualifications (phase 1)

Today `accounts.WorkerProfile` has free-text `skills` and `experience_summary`. Add structured, optional data:

`WorkerQualification` (one per worker, proposed):
- `education_level`: NONE, VOCATIONAL, DIPLOMA, BACHELOR, POSTGRADUATE
- `speciality`: code from a new admin-managed list `Speciality` (same shape as `jobs.Category`: code, name_ar,
  name_en, active, sort_order). Seed a short list; the admin can add.
- `graduation_year` (nullable), `years_experience` (nullable)
- `syndicate_name`, `syndicate_number` (both optional, plain text)
- `reference_name`, `reference_phone` (optional; a past host. If that host has a Wathb business account, show
  it as linked)
- one optional uploaded document (certificate), stored the way payment evidence files are stored

Trust has three visible levels, never a score and never a ranking:

| Level | Arabic | How it is reached |
|---|---|---|
| DECLARED | مصرَّح به | The worker typed it |
| DOCUMENT_CHECKED | موثّق بمستند | A member of the programme's institution (MANAGER or ME), or the Wathb admin, opened the document and approved it. Stored per programme: who, when |
| PROVEN_BY_WORK | مثبت بالعمل | Computed: the worker has verified days in Wathb in the same category. Show the count |

Rules:
- Wathb does not verify qualifications itself by default. The institution does, for its own programme.
- No star ratings, no favourites, no ordering of workers by any of this. This is an existing product rule.
- The document is visible only to members of an institution whose programme lists the worker, and to the admin.
  Never to hosts, donors, or other institutions. Add this to the consent text shown before upload.
- National ID is still not collected.
- Candidates: an institution may tick workers from the pool of Wathb workers who filled qualifications and
  consented to be visible to institutions for this purpose (a new, separate consent, off by default). Ticking adds
  them to the programme's list (`EligibleWorker`). The institution's own imported list keeps working as today.

## 8. Placements and days (phase 2)

### Shape

Existing chain, unchanged: `JobListing` (one `work_date`) -> `JobApplication` -> `Assignment` (unique per job and
worker) -> `AttendanceRecord` / `CompletionRecord` -> `WageObligation` (one per assignment).

New, proposed:
- `Placement`: programme, business (host), title, description, speciality, category, location, `start_date`,
  `end_date`, working weekdays, `start_time`, `end_time`, `daily_wage` (agorot), `seats`, status
  (DRAFT, PUBLISHED, RUNNING, ENDED, CANCELLED).
- `PlacementApplication`: placement, worker, status (PENDING, OFFERED, REJECTED, WITHDRAWN).
- `PlacementSeat`: placement, worker, frozen terms snapshot (same idea as `Assignment.terms_snapshot`), frozen
  payee wallet, status (OFFERED, ACCEPTED, ACTIVE, PAUSED_UNPAID, WITHDRAWN, TERMINATED, COMPLETED).

Each work day of a seat is a real `JobListing` + `JobApplication` + `Assignment`, created by the system and
linked back with a nullable `placement_seat` foreign key. This is the central design choice: days stay ordinary
day records, so attendance, disputes, wage obligations, proof levels, the day log, statements and reports keep
working without a second implementation.

Day records are generated one day ahead (a scheduled job at a fixed Gaza time, plus generation on demand when the
seat is accepted for today), not all at once. A paused, withdrawn or terminated seat simply stops generating.

### Rules

- A placement can be posted only by a business that is in the programme (`ProgrammeBusiness`), only inside the
  programme's dates, and only while `PLACEMENTS_ENABLED` is on.
- Hours are validated against `daily_hours_cap` and `weekly_hours_cap`.
- The wage is entered per day. The app shows the monthly equivalent for information (daily wage times working
  days in a month), labelled as an estimate.
- A placement is visible only to workers on the programme's list. Reuse `worker_programme_filter`.
- System-generated day listings never appear in any browse or search list (worker app, business "opportunities"
  list, donor pages). They appear only inside the placement's own screens and in the programme's records.
- One application, one offer, one acceptance for the whole placement. Acceptance freezes the terms and the
  worker's wage wallet for the whole seat.
- A worker can hold one active seat at a time across all placement programmes. An attempt to accept a second is
  refused with a clear message. (This is the in-app part of "no duplication". Matching against outside lists is
  the institution's job, section 13.)
- A worker with a seat may still apply to ordinary day opportunities on days they are not working.

### Each day

1. The worker confirms attendance, as today.
2. At the end of the day the worker marks the day done, as today, but the wording does not ask for the wage:
   "أتممت يوم عملي".
3. The host confirms the day. If the host does nothing for 24 hours, the day is confirmed automatically, as
   today. The host may dispute, as today.
4. On confirmation a `WageObligation` is created for the day with `due_date` = last day of the pay period plus
   `pay_grace_days`. The day is now **recorded**.
5. A day is never recorded by the host alone. On the work day itself the host may record a day for a worker who
   worked without confirming attendance («تأكيد إتمام اليوم» with no record of the worker): that record is only a
   request, told to the worker as «سجّلت الجهة المستضيفة إتمام اليوم. هل هذا صحيح؟», and the day is recorded only
   when the worker confirms it. The clock never confirms a host-submitted record (attendance or completion) on a
   placement day. The host cannot record before the work date, nor after it.
6. Every path that records a day or creates its wage needs an act of the worker: the worker's completion confirmed
   by the host, by the host's button, or by the 24-hour rule; the worker's attendance, after which the cycle opens
   the completion as the worker and the 24-hour rule confirms it; or the host's request confirmed by the worker.
   The admin records nothing (disputes are the admin's path).

## 9. Absence, excuse, termination, withdrawal (phase 3)

- A generated day with no act of the worker by the end of its hours becomes ABSENT: an attendance the worker
  submitted (or confirmed when the host submitted it), or a completion the worker submitted or confirmed. A record
  the host alone made does not keep the day from turning absent; when the day turns absent, the host's pending
  request is dropped (audited, the host told) and a host-submitted attendance still unconfirmed is cancelled. No
  wage obligation is created. The placement continues.
- An ABSENT or EXCUSED day can never receive attendance, a completion or a wage, from the worker, the host or the
  admin: «سُجِّل هذا اليوم غيابًا، ولا يُسجَّل إتمامه. للعامل أن يضيف عذرًا من صفحة مقعده.» (the host), and the
  worker's and admin's sentences alike (`placements.absence.ABSENT_REFUSED`). No generated day ever holds both an
  absence and a completion or a wage (`placements.absence.inconsistent_days`, checked by the tests).
- The worker can add an excuse to an absent day from their phone: kind (illness, family, security or road
  closure, other) and a short note. Excuses are visible to the host and to the institution.
- When a seat has `absence_threshold_days` consecutive absent days without an excuse, the host may send a
  termination request. The request goes to the institution. A MANAGER of the institution approves or refuses.
  The host can never end a seat by itself.
- The worker may withdraw at any time with a reason. Their recorded days stay owed and are paid at the period's
  close. The institution is told, so it can add another beneficiary.
- When a seat ends early for any reason, the institution may open the seat again for another listed worker
  (a new seat on the same placement).
- Every one of these events is written to the audit log (`audit`) and listed in the programme's reports.

## 10. Paying by period (phase 4)

New, proposed: `PeriodPay`: seat, `period_start`, `period_end`, the recorded days it covers, `total_amount`,
`due_date`, status (OPEN, DUE, DECLARED, AWAITING_ACK, VERIFIED, DISPUTED, LATE).

- At the end of a period a `PeriodPay` is closed for each seat with at least one recorded day. The host sees one
  amount and the list of days behind it.
- The host makes one transfer to the worker's frozen wallet and records one transaction number, with the same
  screens used today for a single day.
- The worker confirms once that the full amount arrived. That one confirmation marks every covered
  `WageObligation` as `VERIFIED_PAID` with proof level `WORKER_ACK`, in one database transaction, through the
  existing `mark_verified_paid`. The days are now **verified**.
- The worker may instead report that the amount was short or did not arrive. All covered days become disputed
  and follow the existing dispute process. No partial confirmation in this version.
- There is no automatic confirmation of a period payment. Reminders and the admin's phone follow-up
  (`ADMIN_PHONE` proof level) work as they do today.
- Support owed by the programme is computed from verified days only, as today. For a placement programme the
  statement period follows `pay_period`. Reuse the statement models if they fit a monthly span; otherwise say so
  in the pull request before building a parallel one.

### Late pay

- If a `PeriodPay` reaches its `due_date` with no payment recorded and no approved extension, it becomes LATE:
  the seat becomes PAUSED_UNPAID, no new day records are generated for it, and the institution's members and the
  Wathb admin are notified the same day.
- Recording the payment lifts the pause. Days missed during the pause are not created afterwards.
- The worker sees a plain message: the wage for the period is late, since which date, and how to report it.

## 11. Extensions (phase 5)

New, proposed: `PayExtensionRequest`: period pay, reason kind, note, `requested_until`, status (PENDING,
APPROVED, REFUSED, REROUTED), decided by, decided as (WATHB or INSTITUTION), decided at.

- Only the host can ask, only before the `due_date`, once per period pay.
- Reason kinds. Technical: fault in the Wathb app; wallet service unavailable; internet outage in the area;
  a fault that blocked recording or confirming. Not technical: cash shortage; administrative delay at the host;
  disagreement about the number of days; other.
- **Technical reasons are decided by the Wathb admin. All others are decided by a MANAGER of the institution.**
- If the Wathb admin finds a "technical" request is not technical, they reroute it to the institution. They do
  not refuse it themselves.
- An approved request moves the `due_date` to `requested_until`. A refused or unanswered request leaves it.
- The worker is told of every request and every decision, with the new date. The worker's right to dispute
  stays.
- The institution always sees every request and decision, including the ones Wathb decided. This matters most
  when the fault was Wathb's own.
- Every request and decision is in the audit log and in the donor reports: how many, which host, how many days.

## 12. Institution portal, reports, isolation (phases 6 and 7)

Portal (`/org/`), for placement programmes:
- Dashboard: recorded days and verified days as two separate numbers, seats by status, late period pays,
  open extension requests, open termination requests.
- Day log: a "recorded / verified" column and an absence marker.
- A page per placement: seats, days, period pays.
- Decisions: approve or refuse termination requests and non-technical extensions (MANAGER only).
- Qualifications: review documents and approve them (MANAGER or ME).
- After the programme ends, for `retention_months`: how many seats' workers still record days at the same host
  without support. Those later days are ordinary unsupported days; the link to the old seat is kept for this
  count only.
- Reports (monthly, final, CSV and printable): add recorded versus verified days, absences and excuses,
  terminations and withdrawals, late pays, extensions, retention.
- Workers stay under pseudonyms according to `worker_visibility`, exactly as today.

Isolation, each with its own test:
1. A worker who is not on the programme's list cannot see or open a placement, by list or by direct ID.
2. Generated day listings do not appear in any browse list for any role.
3. Wathb Fund balances and programme balances never mix. A placement programme cannot have funding path FUND.
4. Public pages, donor pages and campaign figures are unchanged by any placement data.
5. With `PLACEMENTS_ENABLED` off, API responses are byte-identical to today's for the existing endpoints.
6. An app version that does not know placements keeps working: it never receives placement items.

## 13. Outside systems

- Wathb imports the institution's list and exports its own records. It does not register job seekers for its
  own account and does not present itself as a national registry.
- Wathb does not match names against the Gaza Cash Working Group lists. It gives the institution an export of
  the programme's list in a plain file so the institution can do the matching itself.
- No payment provider integration is part of this work. Transfers stay manual with a recorded transaction
  number, as today.

## 14. Apps (phase 8)

Android and iPhone, both, in one release each after the server work is merged:
- Worker: a "فرصة عمل ممتدة" card with dates, hours, daily wage and the monthly estimate; apply; accept the
  offer once; a seat screen with the calendar of days (attended, absent, recorded, verified); daily attendance
  and "أتممت يوم عملي"; add an excuse; the period's amount and "تأكيد استلام الأجر" for the whole period;
  withdraw; messages for late pay and extensions.
- Host: post a placement inside a programme; applicants; offer; a seat screen; confirm days; the period's amount
  and the transfer screens; ask for an extension; ask for termination.
- Qualifications form in the worker's profile, with the consent text.
- All of it hidden unless the server says placements are on.

## 15. Phases and pull requests

One pull request per phase, in this order. A phase is not started until the previous one is merged.

| # | Phase | Touches money states |
|---|---|---|
| 1 | Setting, programme kind and settings, host kind, qualifications and their review | No |
| 2 | Placements, applications, seats, day generation, daily attendance and confirmation | No |
| 3 | Absence, excuses, termination requests, withdrawal | No |
| 4 | Period pay, one confirmation for many days, late pay and pause | Yes |
| 5 | Extension requests and routing | Yes |
| 6 | Institution portal and reports | No |
| 7 | Isolation tests and figures | No |
| 8 | Android and iPhone | No |
| 9 | A sample placement programme on the demo service and a full run with test accounts | No |

For every pull request:
- Migrations are additive only. No existing column is renamed, retyped or dropped.
- New tests for the phase, and the whole existing suite green.
- A list of every new Arabic and English string.
- A short "what an existing worker or business will notice" line. The expected answer is "nothing".
- Not a draft. Do not merge, do not deploy, do not delete any branch. The founder merges and deploys.
- Phases 4 and 5 are exercised on the demo service before anything reaches production.

## 16. Not in this work

- Monthly wage as a stored basis (the wage stays per day).
- Partial confirmation of a period payment.
- A support share that changes over time. Add later if a programme asks for it.
- Automatic payment confirmation, PalPay, offline mode, national ID.
- Any change to ordinary day opportunities.

## 17. Open points to confirm with the first institution

The length of a placement, the pay period it uses, the kinds of host, the evidence its donor asks for, and
whether it needs anything in sections 5 to 11 set differently. Every number here is a programme setting for this
reason.
