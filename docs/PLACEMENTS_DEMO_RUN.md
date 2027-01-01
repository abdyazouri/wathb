# Placements on the demo service: the sample programme and the full run

For a person with two phones (one as the worker, one as the host), a browser (the institution portal) and the admin
account in the admin app. Spec: `docs/PLACEMENTS.md`, section 15, row 9. Nothing here touches production: the demo
service (`wathb-demo`, settings `yawmiyati.settings.demo`) is a separate SQLite database rebuilt on every deploy and
on every restart, and only `/org/`, the mobile API and the donor pages are served there. The ops web panel
(`/ops/`) is not served on the demo: the Wathb admin's two placement actions in this run go through the admin app
and, for the one decision the apps have no screen for, one API call (step 10).

**The iPhone column is unverified.** The iPhone screens of phase 8 were compiled (app and test bundle) and installed
on a phone through devicectl, never run under Xcode: the user's iPhone runs an iOS newer than the available Xcode
supports, and the Simulator is not used. The first hand run (1 January) found the display issues fixed in
`fix/placements-app-hand-run`; treat every iPhone cell below as "expected, to be confirmed" until someone runs this
on an iPhone and ticks it. The Android cells were built and unit-tested, and still need the hand checks in section 6.

## 1. Before the run: settings and the seed

On the demo service in Render (names only; the values live in Render):

| Variable | Why |
|---|---|
| `PLACEMENTS_ENABLED=true` | Turns the placement endpoints, pages and the cycle steps on, and makes the build seed the sample programme. Off by default; never set on production by this phase. |
| `DEMO_ADMIN_PHONE`, `DEMO_ADMIN_PASSWORD` | Already there (seed_org_demo): the Wathb admin of the demo. |
| `DEMO_HOST_PHONE`, `DEMO_HOST_PASSWORD` | New, optional: the host's phone for this run (the association that hosts two of the three sample placements). |
| `DEMO_PLACEMENT_WORKER_PHONE`, `DEMO_PLACEMENT_WORKER_PASSWORD` | New, optional: the test worker, for the worker's phone. The seed gives this worker a running seat that works every day of the week and one period already declared by the host (see below). |
| `DEMO_PLACEMENT_MANAGER_LOGIN`, `DEMO_PLACEMENT_MANAGER_PASSWORD` | New, optional: a MANAGER of the sample institution who can sign in at `/org/login/` and decide requests. The read-only sample entry (`/org/sample/`) cannot decide anything. |

Rules the seed enforces: the three phone numbers must differ from each other and from every number the demo already
uses; passwords have at least 12 characters; the manager login is an email address. A pair set half way (one of the
two variables) stops the build with the variable's name. Nothing is ever printed.

The seed runs by itself at the end of `build_demo.sh` when `PLACEMENTS_ENABLED` is true:

```
python manage.py seed_placement_demo
```

Its guards: refused unless the settings are the demo's (`DEMO_MODE`), the database is SQLite, `PLACEMENTS_ENABLED`
is on and the sample institution («مؤسسة تجريبية») already exists (seed_org_demo first). Idempotent: a second run
finds the programme and changes nothing. It adds only; the /org/ demo programme, the sample programme, the «وَثْب
يدفع عنكم» programme, every Wathb Fund row and every payment row stay as they are.

What it creates, dated from the day it runs (T): one programme «برنامج التشغيل الممتد (مثال)» under the sample
institution (kind PLACEMENT, list eligibility, the institution pays, monthly periods, 3 grace days, threshold 3),
two hosts of different kinds (a company and an association), nine listed workers under pseudonyms, four placements
and nine seats, with every state on the portal: eight verified periods, two awaiting the worker, one disputed, two
late (one with its seat paused, one on the withdrawn seat), one technical extension approved by Wathb, one technical
extension rerouted and pending with the institution on that late pay (asked the evening its period closed, rerouted
the next morning; nobody paid it), one pending termination request, two absences (one excused), one withdrawal, one completed
placement whose worker then recorded two ordinary days at the same host (the retention count, shown by the portal
once the programme itself has ended). Every transfer reference starts with `TEST-`; every name says «مثال»; no
figure in it may be presented as real.

The fourth placement is the hand run's own: «عامل مشتل (مثال)» at the association, running since the first day of
the month before last, working all seven days of the week, with one seat held by the test worker. So the day flow
(check in, «أتممت يوم عملي», the host's confirmation) is reachable on a Friday or a Saturday too, and the test
worker's phone already holds one period «بانتظار تأكيد العامل» (the month before last, declared by the host with a
`TEST-` reference), so «تأكيد استلام الأجر» and «أبلغ عن مشكلة في الأجر» can be tried at once; last month's period is
paid and confirmed, and this month's is running.

On the free plan the demo sleeps after 15 minutes without a request and restarts from the seeded data: the live
steps below are lost then. Walk the run without a pause longer than that, or redo it from step 4.

## 2. The accounts and their roles

| Role | Where | Account |
|---|---|---|
| Wathb admin | the admin app («وَثْب تجريبي» build, admin sign-in) and one API call | `DEMO_ADMIN_PHONE` |
| Host (the association) | the business app on the host's phone | `DEMO_HOST_PHONE` |
| Worker (the test worker: a running seat, a period to confirm) | the worker app on the worker's phone | `DEMO_PLACEMENT_WORKER_PHONE` |
| Institution manager | browser, `/org/login/` | `DEMO_PLACEMENT_MANAGER_LOGIN` |
| Institution, read only | browser, `/org/sample/` (no password; every POST refused) | the sample's members |

Passwords are set only in Render's environment, read by the seed, and never written anywhere else.

## 3. What the seeded data shows before anyone acts

| Where | What to see |
|---|---|
| Portal, «البداية» or `/org/?programme=<id>` | A second programme in the switcher: «برنامج التشغيل الممتد (مثال)». The dashboard cards: recorded days and verified days as two numbers, seats by status (مكتمل ٣، متوقف: أجر متأخر ١، انسحب ١، مقبول ٢، مقعد معروض ١، نشط ١), two late period pays, one open extension request, one open termination request; the attention list links to each. The admin app's programme summary shows the same day numbers («الأيام المسجَّلة» with its three parts, «أيام خارج المسجَّلة»). |
| Portal, «فرص العمل الممتدة» | Four placements with their hosts, dates, wage and seats; under each seat its days (generated, attended, recorded), absences and excuses, and each period pay with its status (مدفوع ومؤكَّد، بانتظار تأكيد العامل، متنازَع عليه، متأخر) and extension. |
| Worker app, the test worker | «مهامي»: the seat «عامل مشتل (مثال)» with its days, today's included whatever the weekday; «أجور الفترات» on the seat screen: the month before last «بانتظار تأكيد العامل» with both buttons, last month «مدفوع ومؤكَّد», this month «الفترة جارية». |
| Host app | «الأجور»: the test worker's declared period among the periods of the association's seats, in the host's words («سُجِّل الدفع برقم العملية … بانتظار تأكيد العامل»). |
| Portal, «طلبات الإنهاء» | The pending request on the paused seat, with the absent days; «قبول» / «رفض» for the manager only. |
| Portal, «طلبات التمديد» | The approved technical request (decided by وَثْب) and the rerouted one pending with the institution, each dated before its own reroute or decision. |
| Portal, «كشف الفترة» | Per host and per month: verified days, other-proof days, wages confirmed, support owed. |
| Portal, «الكشوف» | The weekly ledger: the verified placement days count like any supported day. |
| Portal, «التقارير» | Per month: recorded versus verified, absences and excuses, late pays, extensions, terminations and withdrawals. |
| Admin app, «نزاعات الأجور» | The disputed period's days marked «فرصة عمل ممتدة» with the period and its amount, and «الدفع تم (الفترة)» / «الدفع لم يتم (الفترة)». |
| Worker app, worker with the paused seat (not the test worker) | Not reachable with the test accounts: the seeded workers have no password. The states are read on the portal. |

## 4. The live run, step by step

Each row names who acts, the action, and what must appear. "Worker phone" and "Host phone" hold for Android; the
iPhone shows the same screens and strings but is unverified (see the top of this page).

| # | Who | Action | Worker phone | Host phone | Institution portal | Admin |
|---|---|---|---|---|---|---|
| 1 | Admin | (Seeded) The programme exists with its hosts and list. | | | Programme in the switcher. | |
| 2 | Institution | (Seeded) The list is on. The manager signs in at `/org/login/`. | | | «العمال» shows nine pseudonyms with `TEST-W` references. | |
| 3 | Host | Open «فرص العمل»: the section «فرص العمل الممتدة» lists the three running or upcoming placements of the association; open the running one («مرشد زراعي ميداني (مثال)»). | | Placement screen: terms, «المتقدّمون» (empty for this one), «المقاعد» (one متوقف: أجر متأخر, one انسحب). | «فرص العمل الممتدة» shows the same seats. | |
| 4 | Worker | Open «الرئيسية»: the card «فرصة عمل ممتدة» with dates, hours, daily wage and the monthly estimate («تقدير شهري للاطلاع: … ₪», a whole number); open it and «تقدّم لفرصة العمل الممتدة». | «طلبك: قيد الانتظار» in «طلباتي» under «فرص العمل الممتدة». | The applicant appears under «المتقدّمون». | | |
| 5 | Host | «عرض مقعد» on the applicant. | Notification «عُرض عليك مقعد في فرصة عمل ممتدة»; in «طلباتي»: «عُرض عليك مقعد. اقبل العرض مرة واحدة أو ارفضه». | The applicant leaves «المتقدّمون» (the line says who was offered a seat shows under «المقاعد»). | A new seat «مقعد معروض» under the placement. | |
| 6 | Worker | «راجع الشروط واقبل» then «أقبل المقعد». | Refused with «لديك مقعد نشط في فرصة عمل ممتدة أخرى»: one held seat per worker, and the test worker already holds the seeded one. The offer stays; it is accepted at step 15, after the withdrawal. | | The seat stays «مقعد معروض». | |
| 6b | Worker | Open «مهامي», the seeded seat «عامل مشتل (مثال)». | The seat screen: status نشط, the terms (dates, working days, hours, wage, pay period and grace), the frozen wallet «محفظة الأجر المجمّدة», today's day in «أيام العمل» (every weekday is a working day here). | | The seat is «نشط»; the day is in the day log. | |
| 7 | Worker | Open today's day («افتح اليوم»): check in, then «أتممت يوم عملي» (not «واطلب أجري»). | The day shows «حضر» then «أتمّ». No wage buttons on the day. | «المهام» shows the day under «أيام فرص العمل الممتدة», apart from the daily tasks, with «تأكيد إتمام اليوم». | Day log: the recorded / verified column. | |
| 8 | Host | «تأكيد إتمام اليوم». | The day shows «مسجَّل»; on the day screen the note that its wage is paid with the period, and «أجور الفترات من صفحة المقعد». No «تحويل الأجر» opens. | The toast «سُجِّل اليوم، ويُدفع أجره مع الفترة». «الأجور» does not list the day; the section «أجور فرص العمل الممتدة» shows the period once it closes. | The seat's period pay «الفترة جارية» with one day and its amount. | |
| 8b | Host | On a day of a seat whose worker did not check in or finish (any seeded seat's day, while its hours run): «تأكيد إتمام اليوم» with no record of the worker. | (Seeded worker, no phone.) The day is recorded only when the worker confirms it; the clock never does. | The card reads «أتمّ» with «سجّلت إتمام اليوم، وهو بانتظار تأكيد العامل.»; the toast «أُرسل التسجيل إلى العامل ليؤكده». On a day already «غائب» or «غائب بعذر» there is no button, only the sentence that points the worker to the excuse; the server refuses the same. | | |
| 9 | Host | On the paused seat (seeded, late period): «تحويل أجر الفترة» on the period screen, type a `TEST-` transaction number, «حوّلت أجر الفترة». | (Seeded worker, no phone.) | The period becomes «بانتظار تأكيد العامل»; the seat resumes «نشط» from the next day; no day is created for the paused days. | The late pay card goes to zero; the seat shows نشط; «الكشوف» unchanged until the worker confirms. | |
| 10 | Admin | The rerouted extension is already with the institution. For a fresh technical request: the host asks «طلب تمديد موعد الدفع» with a technical reason on a closed period that is due and unpaid (the button exists only there; a running period refuses with «لا يُطلب التمديد قبل إغلاق الفترة»); the admin decides with one call (the apps have no screen for it). | Notification of the request and later of the decision, with the date. | The request shows under the period card with its state. | «طلبات التمديد»: the request, who decides it, the days asked. | Approve or reroute with the API call in section 5. |
| 11 | Institution | «طلبات التمديد»: «قبول» on the rerouted request (manager only). | Notification «قُبل تمديد موعد الدفع إلى …». | The period's due date moves. | The request shows «مقبول · المؤسسة». | |
| 12 | Institution | «طلبات الإنهاء»: «قبول» or «رفض» on the pending request. | (Seeded worker.) | Notification to the host. | The seat becomes «أُنهي» on approval, or stays as it was. | |
| 13 | Worker | On the seeded seat's screen, the period «بانتظار تأكيد العامل» (the month before last, declared by the host): «تأكيد استلام الأجر» through Face ID or fingerprint (or the password), or «أبلغ عن مشكلة في الأجر». | Confirmed: «مدفوع ومؤكَّد», its days «موثّق». Reported: «متنازَع عليه». | «الأجور» shows the period confirmed or disputed. | «فرص العمل الممتدة»: the period in its new state. | On a report, «نزاعات الأجور»: one card for the period (its amount, its days, the status), marked «فرصة عمل ممتدة»; settle with «الدفع تم (الفترة)» or «الدفع لم يتم (الفترة)», never day by day. |
| 14 | Worker | «الانسحاب من المقعد» on the seeded seat, with a reason. | Seat «انسحب»; the reason on the seat screen. | Notification; the seat frees. | Seat «انسحب» with the reason; an email to the members. | |
| 15 | Worker | Back in «طلباتي»: «راجع الشروط واقبل» then «أقبل المقعد» on the offer of step 5 (end of the run). | Accepted now: status نشط; «أيام العمل» names the first working day when today is not one («أول يوم عمل: …»), or shows today's day. A second accept is refused. | Notification «قبل العامل مقعده». | The seat is «نشط». | |

Timing on the demo: periods are monthly and the cycle runs every 15 minutes. A period closes the day after its
month ends; a late state needs the due date to pass. The seeded data already holds every slow state, so the live
steps show the day flow and the decisions, and the seeded seats show the rest.

## 5. The admin's API call (the only step without a screen)

The admin app signs in with `DEMO_ADMIN_PHONE`; the same credentials get a token from the API. Replace the
placeholders; never paste the password into a file or a chat.

```
# a token (the response holds "access")
curl -s -X POST https://<demo host>/api/v1/auth/login/ -H "Content-Type: application/json" \
  -d '{"phone": "<DEMO_ADMIN_PHONE>", "password": "<DEMO_ADMIN_PASSWORD>"}'

# the requests waiting for the admin
curl -s https://<demo host>/api/v1/placements/extension-requests/?pending=1 \
  -H "Authorization: Bearer <access>" -H "X-Wathb-Placements: 1"

# approve, or reroute to the institution (no admin refuse)
curl -s -X POST https://<demo host>/api/v1/placements/extension-requests/<id>/approve/ \
  -H "Authorization: Bearer <access>" -H "X-Wathb-Placements: 1" -H "Content-Type: application/json" -d '{"note": "..."}'
curl -s -X POST https://<demo host>/api/v1/placements/extension-requests/<id>/reroute/ \
  -H "Authorization: Bearer <access>" -H "X-Wathb-Placements: 1" -H "Content-Type: application/json" -d '{"note": "..."}'
```

## 6. Hand checks from the phase 8 report (both apps)

Tick each on Android; tick again on an iPhone when one can run the build.

- [ ] With `PLACEMENTS_ENABLED` off on the server (or a worker on no programme list): home, «شغلي», «حسابي», the
      business tabs and the admin's disputes look exactly as before. No card, section, menu item or form field.
- [ ] Worker: the card on «الرئيسية»; apply; the offer in «طلباتي»; accept once (a second accept refused); the
      calendar on the seat; check in and «أتممت يوم عملي» on the day; the period's «تأكيد استلام الأجر» through
      Face ID or fingerprint (or the password when the phone has none); the report; an excuse on an absent day;
      withdrawal with a reason.
- [ ] Worker: a paused seat shows the plain late message with the date and how to report; an extension request
      and its decision show on the period card.
- [ ] Host: the section in «فرص العمل»; the form (dates, weekday chips, times, wage in shekels, seats); publish;
      offer; the seat screen; «تأكيد إتمام اليوم» without the transfer screen opening; the period screen's
      transfer with one transaction number; the extension sheet refuses a date after the server's maximum; the
      termination request appears only after the server's streak.
- [ ] Host: «الأجور» never lists a generated day; the period pays sit in their own section.
- [ ] Admin: the mark on a placement day's wage and dispute; the period settlement; the stale-wage card without the
      per-day call button on a placement day.
- [ ] Notifications: a placement push opens the right screen for each role.
- [ ] iPhone only: the right-to-left layout of the new sheets and pickers (compiled, never run).
- [ ] Both: every new string reads as in the phase 8 list; no raw error code ever shows (a `placement_period`
      answer reads as a plain sentence).

## 7. The automated full run

`backend/placements/tests/test_demo_run.py` drives the same life through HTTP only, in order, with the header on
every app call: the admin creates the programme in the ops panel, the institution uploads the list in the portal,
the host posts and publishes, the worker applies, offer, accept, the cycle generates the days, attendance and
completion, an absence and its excuse, the period closes, one transfer, one confirmation, support owed in the weekly
ledger and in the period statement, then a second period that is extended by the institution, goes late anyway,
pauses the seat, is paid, resumes without creating the missed days, and the final report. It runs with the whole
suite:

```
cd backend && python3 manage.py test --settings=yawmiyati.settings.test --parallel 1
```
