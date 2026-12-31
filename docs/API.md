# API Design — Yawmiyati

## Base URL

```
Development (Mac host):  http://localhost:8000/api/v1/
Android emulator:        http://10.0.2.2:8000/api/v1/
```

## Conventions

### Authentication

All endpoints except `/api/v1/auth/register/` and `/api/v1/auth/login/` require:

```
Authorization: Bearer <access_token>
```

### Response Envelope

Success responses return the resource directly or as a paginated list:

```json
{
  "count": 42,
  "next": "http://...",
  "previous": null,
  "results": [...]
}
```

Error responses:

```json
{
  "error": "validation_error",
  "detail": "Human-readable message",
  "fields": {
    "wage_amount": ["This field is required."]
  }
}
```

### HTTP Status Codes

| Code | Meaning |
|------|---------|
| 200 | Success |
| 201 | Created |
| 204 | Deleted / No content |
| 400 | Validation error or bad request |
| 401 | Not authenticated or token expired |
| 403 | Authenticated but not authorized |
| 404 | Not found (or ownership denied) |
| 409 | Conflict (e.g., duplicate application) |
| 429 | Rate limited |
| 500 | Server error (details not exposed) |

### Pagination

Default page size: 20. Max: 100. Query params: `?page=2&page_size=50`.

### Filtering and Ordering

Supported via query parameters where documented. Example:
```
GET /api/v1/jobs/?status=PUBLISHED&city=khan_younis&ordering=-work_date
```

## Endpoint Index

### Auth

```
POST /api/v1/auth/register/
POST /api/v1/auth/login/
POST /api/v1/auth/token/refresh/
POST /api/v1/auth/logout/
GET  /api/v1/auth/me/
PATCH /api/v1/auth/me/
POST /api/v1/auth/consent/
```

**Consent.** Registration sends `consent_version`; the server accepts `CONSENT_REQUIRED_VERSION` (Render env var, default 1) up to the current version (2, `backend/accounts/consent.py`) and records it with `accepted_at`. `GET auth/me/` returns `consent_required`. When `CONSENT_REQUIRED_VERSION` is raised above a worker's or business's recorded version, every other call answers `403` with `"error": "consent_required"` (except `auth/me`, `auth/consent`, `notifications/devices` and `auth/delete-account`) until they send `POST auth/consent/ {"consent_version": 2}`, which records the version and date and writes a `consent_accepted` audit event. Admins are never asked.

### Reports and blocks (moderation)

```
POST   /api/v1/moderation/reports/            (worker: {"job", "reason", "note"}; business: {"application", "reason", "note", "block"})
GET    /api/v1/moderation/blocks/             («المحظورون»: the blocks I made)
POST   /api/v1/moderation/blocks/             (worker only: {"job"} blocks that opportunity's business)
DELETE /api/v1/moderation/blocks/{id}/        (unblock; only the one who blocked)
GET    /api/v1/admin/reports/?status=OPEN     (admin; open first, newest first)
POST   /api/v1/admin/reports/{id}/resolve/    (admin: {"action": dismiss | cancel_job | suspend_business | deactivate_worker, "note"})
```

Reasons: `OFFENSIVE`, `FAKE_OR_SCAM`, `TERMS_MISMATCH`, `HARASSMENT`, `OTHER`; note at most 500 characters. A block works both ways: the worker no longer sees the business's opportunities (list, map, detail, apply, notifications about them) and the business no longer sees his applications. Blocking ends open applications (worker blocks: withdrawn, a pending offer declined; business blocks: rejected, a pending offer cancelled) without notifications, and never touches agreed work (accepted tasks, wages, payment declarations, disputes, wage reminders). A business blocks a worker only by reporting him with `"block": true`. Reports and blocks by test accounts are test data (`is_test`). Every report, block, unblock and admin action is in the audit log.

### Workers

```
GET   /api/v1/workers/profile/
PATCH /api/v1/workers/profile/
```

### Placements (phase 1, behind `PLACEMENTS_ENABLED`)

Every endpoint below answers `404` while `PLACEMENTS_ENABLED` is `False` (the default), and no existing response
carries a new key then. See `docs/PLACEMENTS.md`.

```
GET    /api/v1/workers/qualification/             the worker's own record (created empty on first read), consents,
                                                   trust levels, the choice lists and the consent texts
PATCH  /api/v1/workers/qualification/             education_level, speciality (code), graduation_year, years_experience,
                                                   syndicate_name, syndicate_number, reference_name, reference_phone
POST   /api/v1/workers/qualification/consents/    {"kind": DOCUMENT_UPLOAD | CANDIDATE_VISIBILITY, "given": true|false}
POST   /api/v1/workers/qualification/document/    multipart "file" (JPEG, PNG, PDF); 410 while
                                                   QUALIFICATION_DOCUMENTS_ENABLED is False; 400 without the consent
GET    /api/v1/workers/qualification/document/    the worker's own file
DELETE /api/v1/workers/qualification/document/
GET    /api/v1/placements/specialities/           active specialities (any signed-in user)
GET    /api/v1/admin/specialities/                (admin) every speciality
POST   /api/v1/admin/specialities/                (admin) {"name_ar", "name_en", "category"?, "sort_order"?}
PATCH  /api/v1/admin/specialities/{id}/           (admin) edit, stop ("active": false) or reactivate
```

Phase 2 (section 8), the same 404 while off:

```
GET/POST placements/placements/                   host: its placements (POST: a draft, {programme?, title, description?,
                                                   speciality?, category?, location_address?, location_city?, start_date,
                                                   end_date, working_weekdays [0 Monday .. 6 Sunday], start_time, end_time,
                                                   daily_wage (agorot), seat_count?}); worker: the open placements of
                                                   programmes whose list they are on; admin: all
GET/PATCH placements/placements/{id}/             detail (with monthly_estimate, computed, never stored); PATCH a draft
POST   placements/placements/{id}/publish/        host; the posting rules: in the programme and its dates, hours under the
                                                   programme's daily and weekly caps, a future start
POST   placements/placements/{id}/cancel/         host, before the start and before any accepted seat
POST   placements/placements/{id}/apply/          worker, once (409 on a second)
GET    placements/placements/{id}/applications/   host, admin
POST   placements/placements/{id}/applications/{app}/offer/ | reject/     host, admin (one offer: a seat OFFERED)
POST   placements/placements/{id}/applications/{app}/withdraw/            worker, while pending
GET    placements/placements/{id}/seats/          host, admin; the worker sees only their own
GET    placements/seats/                          worker: own seats; host: the seats on its placements
GET    placements/seats/{id}/                     parties and admin, with the days
POST   placements/seats/{id}/accept/ | decline/   worker; acceptance freezes the terms and the wage wallet for the whole
                                                   seat and refuses a second held seat («لديك مقعد نشط...»)
GET    placements/seats/{id}/days/                the generated days with their state: UPCOMING, ATTENDED, DONE,
                                                   RECORDED, VERIFIED
GET    org/programmes/{id}/placements/            institution API (MANAGER, ME): placements, seats, days, pseudonyms
```

Each work day of an active seat is a real `JobListing` + `JobApplication` + `Assignment` in the accepted state, linked by
`JobListing.placement_seat`, generated one day ahead by the scheduled cycle (`run_cycle`, and `manage.py
generate_placement_days`): today's missing days always, tomorrow's from 20:00 Gaza time. Generated days never appear
in `jobs/`, `admin/businesses/{id}/jobs/`, `workers/applications/`, the observer dashboard or the pilot summary; they
are seen through the seat's days and counted in the programme's records like any supported day. Attendance,
completion («أتممت يوم عملي»: the assignment JSON carries `completion_label` and `placement_seat_id` while on), the
host's confirmation or dispute and the 24-hour auto-confirm are the existing endpoints. On confirmation the day's wage
is created in status `PENDING` («recorded») with `due_date` at the end of the pay period plus the grace; declaring its
payment day by day is refused (`placement_period`) and it is left out of the same-day reminders and the unpaid list.
Paying by period is phase 4.

Phase 3 (section 9), the same 404 while off:

```
GET    placements/seats/{id}/absences/            parties and admin: the seat's absent days with their excuses, the
                                                   unexcused_streak (dates), absence_threshold_days, may_request_termination,
                                                   end_reason, ended_at, and its termination_requests
POST   placements/absences/{id}/excuse/           worker, once per absent day: {"kind": ILLNESS | FAMILY | SECURITY | OTHER,
                                                   "note"?} (400 already_excused, excuse_kind)
POST   placements/seats/{id}/withdraw/            worker: {"reason"} (required); the seat becomes WITHDRAWN at once
GET    placements/seats/{id}/termination-requests/ parties and admin
POST   placements/seats/{id}/termination-requests/ host, {"reason"?}: 201 once the unexcused run reaches the programme's
                                                   absence_threshold_days (400 below_threshold, request_pending, not_held)
GET    org/programmes/{id}/termination-requests/  institution API (MANAGER, ME): the requests with the seat's absences and
                                                   excuses, pseudonyms, can_decide
POST   org/termination-requests/{id}/approve/ | refuse/   institution API, MANAGER only, {"note"?} (400 not_pending)
```

A generated day whose hours ended (the placement's end time, Gaza time) with no attendance confirmation and no
completion becomes **absent**: the scheduled cycle marks it once (`placements.absence.mark_absences`, before the
supported-day step, so it never gets a completion or a wage); the seat goes on. The seat's days then carry the states
`ABSENT` («غائب») and `EXCUSED` («غائب بعذر») with an `absence` object. The host can never end a seat: it sends a
termination request, which a MANAGER of the institution approves or refuses on the «طلبات الإنهاء» page of the
portal or through the institution API. Approval and a withdrawal both set the seat (TERMINATED, WITHDRAWN) with
`end_reason` and `ended_at`, stop its days (untouched day records from today on are dropped; recorded days and their
wages are not touched) and free the seat: the placement accepts another listed worker within `seat_count`. The
institution's MANAGER and ME members get an email for each request and each withdrawal, under the programme pseudonym.
The `placements` object of `app/rules/` carries the `excuse_kind` list and the texts `absent` and `excused`.

Phase 4 (section 10), the same 404 while off. The first placement endpoints that touch wage states, and only those of
generated days; an ordinary day's wage never passes through them.

```
GET    placements/period-pays/?seat={id}          worker: own; host: its seats'; admin: all
GET    placements/period-pays/{id}/               parties and admin: the covered days with each wage's status and its dispute
                                                   (category, status, outcome, never the text); late_message and report_hint
POST   placements/period-pays/{id}/declare/       host: {"transaction_reference", "payment_date"?}: one transfer for the whole
                                                   period to the seat's frozen wallet (one PaymentDeclaration per covered
                                                   wage, every one AWAITING_ACK); lifts a pause (400 not_payable,
                                                   nothing_covered, reference_required)
POST   placements/period-pays/{id}/confirm/       worker: {"password"?} as wages/{id}/acknowledge/; once for every covered day:
                                                   each wage VERIFIED_PAID with WORKER_ACK through mark_verified_paid, in one
                                                   transaction, or nothing (400 not_awaiting, partial)
POST   placements/period-pays/{id}/report/        worker: {"category": PAYMENT_NOT_RECEIVED | WAGE_DISPUTED, "description"?}:
                                                   every covered day disputed through the existing dispute records
POST   placements/period-pays/{id}/settle/        admin: {"action": verify | reject, "review_notes"}: the settlement of
                                                   wages/{id}/declarations/{dec}/verify/ applied to every disputed covered day
                                                   at once (the per-day endpoint still works as today)
GET    org/programmes/{id}/period-pays/           institution API (MANAGER, ME, FINANCE): read only, pseudonyms
```

A `PeriodPay` is one period of one seat: OPEN while the period runs (recorded days attach to it as they are
confirmed, a running total), DUE once the scheduled cycle closes it after the period's last day (`due_date` =
period end + the programme's `pay_grace_days`), LATE once the Gaza date is past the effective due date with no payment
recorded (the seat becomes PAUSED_UNPAID, generates no days, and the worker, the host, the institution's MANAGER, ME
and FINANCE members and the Wathb admins are told the same day), AWAITING_ACK after the host records the transfer
(which lifts the pause; days missed during it are never created), VERIFIED after the worker's one confirmation,
DISPUTED after the worker's report. There is no automatic confirmation of a period pay; the admin's phone follow-up
(`admin-phone-resolve/`, ADMIN_PHONE) and dispute settlement work per covered day exactly as today, and the period's
status follows its days. A recorded day confirmed after its period's pay was declared joins the current period's
pay. Per-day `acknowledge/` and `dispute-payment/` are refused for a placement day (`placement_period`): the period
is confirmed or reported once. `extended_until` is the phase 5 hook (an approved extension moves the effective due
date). Support owed by the programme still comes from verified days through the weekly ledger, unchanged; see the
phase 4 pull request about monthly statements.

Phase 5 (section 11), the same 404 while off:

```
GET/POST placements/period-pays/{id}/extension/   host (POST: {"reason_kind", "requested_until", "note"?}): one request per
                                                   period pay, before the effective due date, for a date after it and at most
                                                   14 days later (400 after_due, already_requested, until_not_after, too_long);
                                                   GET: parties and admin
GET    placements/extension-requests/             worker: own; host: its; admin: all (?pending=1: the admin's turn)
GET    placements/extension-requests/{id}/
POST   placements/extension-requests/{id}/approve/ | reroute/   admin, on a technical request; there is no admin refuse
GET    org/programmes/{id}/extension-requests/    institution API (MANAGER, ME, FINANCE): every request and decision, Wathb's
                                                   included, with stats (how many, which host, how many days)
POST   org/extension-requests/{id}/approve/ | refuse/   institution API, MANAGER only, on a non-technical or rerouted request
```

Reason kinds: technical (`APP_FAULT`, `WALLET_UNAVAILABLE`, `INTERNET_OUTAGE`, `RECORDING_BLOCKED`), decided by the Wathb
admin; not technical (`CASH_SHORTAGE`, `ADMIN_DELAY`, `DAYS_DISAGREEMENT`, `OTHER`), decided by a MANAGER of the
institution. A request the admin finds not technical is rerouted (`REROUTED`) and then decided by the MANAGER. Approval
calls `periods.extend_due_date` and nothing else moves the date; a refused or pending request leaves it, and a pay still
pending at its due date becomes LATE as in phase 4. The worker is told of every request and decision with the new date,
and keeps `report/`. The period pay JSON carries `extension_request`; `app/rules/` carries the `extension_reason` and
`extension_status` lists and `max_extension_days`.

Phase 7 (section 12, isolation; see `docs/PLACEMENTS_ISOLATION.md`): a client that understands placement items says so
with the request header `X-Wathb-Placements: 1`. Without it, and always while the setting is off, `assignments/`,
`wages/`, `disputes/`, `notifications/`, `admin/disputes/stale-wages/`, `admin/workers/{id}/payable-assignments/`,
`admin/reconciliation/` and `admin/audit-log/` leave out every placement item (a generated day with its records, a
dispute on it, a notification or an audit event about it or about a placement model). Detail routes by id are not
filtered. Observer metrics, the pilot summary, the category usage counts and the Fund's category notice leave generated
days out always; with the setting off the programme ledger leaves them out too, so the institution's responses are
byte-identical to a database without placement activity.

While on, `GET /api/v1/app/config/` carries `placements_enabled: true`, `GET /api/v1/app/rules/` carries a
`placements` object (lists, defaults, texts) and the admin programme JSON carries `placements` (the programme's
kind and settings). Trust has three levels and never a score: `declared`, `document_checked` (per programme, who and
when; a member of the institution or the admin marks it after seeing the certificate, no upload needed) and
`proven_by_work_days` (verified days in the speciality's category). Nothing orders workers by any of it.

### Businesses

```
GET   /api/v1/businesses/profile/
PATCH /api/v1/businesses/profile/
GET   /api/v1/admin/businesses/                    (admin)
PATCH /api/v1/admin/businesses/{id}/verify/        (admin)
PATCH /api/v1/admin/businesses/{id}/suspend/       (admin)
```

### Jobs

```
GET    /api/v1/jobs/                               (worker: published; business: own)
POST   /api/v1/jobs/                               (business)
GET    /api/v1/jobs/{id}/
PATCH  /api/v1/jobs/{id}/                          (business, own)
DELETE /api/v1/jobs/{id}/                          (business, own, draft only)
POST   /api/v1/jobs/{id}/publish/                  (business)
POST   /api/v1/jobs/{id}/cancel/                   (business or admin)

GET    /api/v1/jobs/{id}/applications/             (business: own job)
POST   /api/v1/jobs/{id}/apply/                    (worker)
PATCH  /api/v1/jobs/{id}/applications/{app_id}/    (business: accept/reject offer)
DELETE /api/v1/jobs/{id}/applications/{app_id}/    (worker: withdraw)
```

### Assignments

```
GET   /api/v1/assignments/                         (worker: own; business: own jobs)
GET   /api/v1/assignments/{id}/
POST  /api/v1/assignments/{id}/accept/             (worker)
POST  /api/v1/assignments/{id}/decline/            (worker)
POST  /api/v1/assignments/{id}/cancel/             (business or admin)
```

### Attendance

```
POST  /api/v1/assignments/{id}/attendance/         (worker or business)
GET   /api/v1/assignments/{id}/attendance/
PATCH /api/v1/assignments/{id}/attendance/{rec_id}/confirm/    (other party)
PATCH /api/v1/assignments/{id}/attendance/{rec_id}/dispute/    (other party)
```

### Completion

```
POST  /api/v1/assignments/{id}/completion/         (worker or business)
PATCH /api/v1/assignments/{id}/completion/confirm/ (other party)
PATCH /api/v1/assignments/{id}/completion/dispute/ (other party)
```

### Wages

```
GET  /api/v1/wages/                                (worker: own; business: own jobs)
GET  /api/v1/wages/{id}/
POST /api/v1/wages/{id}/declare-payment/           (business)
POST /api/v1/wages/{id}/acknowledge/               (worker)
POST /api/v1/wages/{id}/dispute-payment/           (worker)
```

### Payment Evidence

```
POST /api/v1/wages/{id}/declarations/{dec_id}/evidence/    (business)
GET  /api/v1/wages/{id}/declarations/{dec_id}/evidence/{ev_id}/file/  (authenticated + authorized)
```

**Disabled:** both answer `410 Gone` («رفع إثباتات الدفع وتنزيلها متوقف حاليًا.») while
`PAYMENT_EVIDENCE_ENABLED` is `False` in `settings/base.py`. No app uses them, and without external
storage the files would not survive a redeploy. Re-enable only together with external storage.

### Disputes

```
GET  /api/v1/disputes/                             (own disputes; admin: all)
GET  /api/v1/disputes/{id}/
POST /api/v1/disputes/                             (worker or business)
GET  /api/v1/disputes/{id}/events/
POST /api/v1/admin/disputes/{id}/assign/           (admin)
POST /api/v1/admin/disputes/{id}/resolve/          (admin)
```

### Funding

```
GET  /api/v1/funding/proposals/                    (funder: own; admin: all)
POST /api/v1/funding/proposals/
GET  /api/v1/funding/proposals/{id}/
GET  /api/v1/funding/proposals/{id}/budget/
POST /api/v1/admin/funding/proposals/{id}/approve/ (admin)
POST /api/v1/admin/funding/proposals/{id}/reject/  (admin)
```

### Notifications

```
GET   /api/v1/notifications/
PATCH /api/v1/notifications/{id}/read/
POST  /api/v1/notifications/read-all/
```

### Admin

```
GET  /api/v1/admin/accounts/
PATCH /api/v1/admin/accounts/{id}/verify/
PATCH /api/v1/admin/accounts/{id}/suspend/
GET  /api/v1/admin/audit-log/
GET  /api/v1/admin/reports/pilot-summary/
GET  /api/v1/admin/reports/pilot-summary/export/   (CSV)
GET  /api/v1/admin/announcements/      (the latest 20 sent, newest first)
POST /api/v1/admin/announcements/      ({"title" ≤80, "body" ≤500, "audience": TESTERS | WORKERS | BUSINESSES | ALL | PHONES,
                                         "phones": [...] for PHONES, "preview": true → {"recipients", "unknown_phones"} without sending})
```

«إرسال إشعار» (iOS admin «أدوات الإدارة»): each active worker or business in the audience gets an in-app
notification of type `ADMIN_ANNOUNCEMENT`, pushed with the admin's title and text as written (other
pushes keep the lock-screen-safe fixed line). TESTERS = the is_test accounts. Kept in the audit log.

Messages the server sends workers by itself (no app update needed):

- **«رسالة الترحيب»**: every new worker, whether he registered in the app or an admin created him, finds an in-app
  notification (`ADMIN_ANNOUNCEMENT`) with the text saved in the web panel (`/ops/people/welcome/`), where it can also
  be turned off. Workers who already have an account do not get it (`notifications/welcome.py`).
- **«فرصة عمل جديدة»**: publishing an opportunity, by its business or by an admin, tells the active, verified workers
  who may apply to it. Type `SUPPORTED_OPPORTUNITIES`, which the apps open the opportunities list for. At most one
  every 6 hours for each worker (`notifications/opportunities.py`).

`admin/workers/` and `admin/businesses/` answer up to 500 a page and applications up to 100: the apps in the stores show
the first page only (`yawmiyati/pagination.py`). A worker's opportunities list leaves out those whose day has passed.

### System

```
GET /api/v1/health/
GET /api/v1/schema/                                (OpenAPI YAML)
GET /api/v1/schema/swagger-ui/                     (Swagger UI, dev only)
```

## OpenAPI Documentation

Available at `/api/v1/schema/swagger-ui/` in development. Generated by `drf-spectacular`.
