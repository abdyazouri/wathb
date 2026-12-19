# البرامج البسيطة وتفويضها للجهات

البرنامج هو المظلّة: كل دعم لأجر يومي في وَثْب يجري داخل برنامج له جهة ومدة وميزانية. **مشرف وَثْب وحده** ينشئ البرنامج ويفوّضه لجهة واحدة (`Programme.institution`)، والجهة تتابعه في صفحات `/org/` (انظر [حساب المؤسسة](INSTITUTION_ACCOUNT.md)) وفي تطبيق الآيفون. الجهات لا تنشئ برامج أبدًا.

الكود: `backend/programmes/`. الفرع: `feature/programmes-ios`، لم يُدمج ولم يُنشر.

## القواعد الثابتة

- **وَثْب لا يلمس المال**، في المسارات الثلاثة كلها. تُسجَّل الدفعات برقم العملية فقط.
- **المبالغ أعداد صحيحة بالأغورة.** في الواجهتين يُرسل كل مبلغ هكذا: `{"amount": 208000, "display": "٢٠٨٠ ₪"}`.
- **سجل التدقيق:** كل كتابة من المشرف تُسجَّل فيه، وكذلك كل طلب للجهة، كمشاهدة صفحة في `/org/`.
- **ما لا تراه الجهة أبدًا:** الهواتف، والمحافظ، والمواقع، ونصوص الاعتراضات، وأرقام عمليات مزوّد الدفع. ترى العمال بأسماء مستعارة («عامل ١٢») أو أعدادًا فقط.
- **رابط تعيين كلمة المرور لمرة واحدة** يُعاد في رد الطلب الذي ينشئه فقط، ولا يُكتب في أي سجل.

## مسارات التمويل الثلاثة (`funding_path`)

| القيمة | المعنى |
|---|---|
| `INSTITUTION_INDIRECT` (الافتراضي): «المؤسسة، من تمويل مانح» | تدفع المؤسسة حصتها لكل منشأة أسبوعيًا من تمويل مانحها. هو مسار برنامج مياسم التجريبي. |
| `INSTITUTION_DIRECT`: «المؤسسة، من ميزانيتها» | تدفع المؤسسة حصتها لكل منشأة أسبوعيًا من ميزانيتها. |

في الحالتين تدفع المؤسسة حصتها لكل منشأة كل أسبوع، ووَثْب لا يلمس المال.
| `FUND` | البرنامج من «صندوق وَثْب». |

**القاعدة:** البرنامج `FUND` إذا وفقط إذا كان نوع جهته `WATHB_FUND` (نوع جهة جديد). يرفض الخادم أي خلاف ذلك. وإن لم يُرسَل المسار عند الإنشاء، يُشتق من نوع الجهة.

المسار يحدد مَن يدفع: مالية الجهة في `INSTITUTION_INDIRECT` و`INSTITUTION_DIRECT`، ومالية صندوق وَثْب في `FUND`. أما حوض الصندوق ونصابه الأسبوعي فيأتيان في مهمة لاحقة.

الحسابات (الأيام والكشوف والدفعات) واحدة في المسارات الثلاثة.

## البرنامج البسيط: الحقول

| الحقل | الوصف |
|---|---|
| `name` | اسم البرنامج |
| `institution` | الجهة المفوَّضة |
| `funding_path` | انظر أعلاه |
| `category` | فئة فرص العمل (قيم `JobCategory`: `FOOD`، `RETAIL`، `CLEANING`…) |
| `start_date` / `end_date` | الأسابيع من السبت إلى الجمعة بتوقيت غزة |
| `reference_daily_wage` | الأجر اليومي المرجعي (أغورة) |
| `support_per_day` | حصة الدعم لكل يوم موثّق (أغورة). لا تزيد على الأجر المرجعي. |
| `operating_days_per_week` | أيام العمل في الأسبوع (١–٧، الافتراضي ٦) |
| `support_budget` | الميزانية (أغورة، أكبر من صفر) |
| `eligibility` | `LIST` أو `OPEN`، انظر أدناه |
| المنشآت المشاركة | `ProgrammeBusiness` |

**قيم ثابتة كما اليوم:**
- سقف اليوم = حصة الدعم لليوم.
- العمال بأسماء مستعارة.
- مذكرة التفاهم واتفاقية مشاركة البيانات غير موقّعتين.
- `share_payment_method` نص وصفي يُملأ تلقائيًا حسب المسار إن لم يُرسَل.

**المرحلة** (`stage`) تُحسب من التواريخ وحدها:
- `BEFORE_START` (قبل البدء)
- `RUNNING` (جارٍ)
- `ENDED` (منتهٍ)

### الأهلية (`eligibility`)
- **`LIST`** (سلوك اليوم): لا يرى فرص البرنامج ولا يتقدّم لها إلا العامل الذي في قائمة الجهة.
- **`OPEN`** (الافتراضي للبرامج الجديدة):
  - يتقدّم أي عامل موثّق، بترتيب المتقدمين المعتاد.
  - يُمنح العامل اسمًا مستعارًا عند أول مهمة مقبولة له في البرنامج، بآلية القائمة نفسها: رقم عشوائي ثابت داخل البرنامج لا يكشف الترتيب.
    - يُحفظ في `EligibleWorker` مع `via_task=true`، ولا يجعل أحدًا مؤهلًا ولا يُعدّ في «القائمة».
    - إن أضافته الجهة لاحقًا إلى قائمتها، يبقى اسمه المستعار نفسه ويصير من القائمة.
    - سجل الأيام في الويب والواجهة يعرض «عامل N» دائمًا، لا «—».
  - تحمل الفرصة الحقل `programme_note`: «هذه الفرصة مدعومة من [اسم الجهة].»
  - في `LIST` يكون الحقل `null`.

الترحيل `programmes 0002` يجعل البرامج الموجودة `INSTITUTION_INDIRECT` و`LIST`، فلا يتغيّر برنامج مياسم التجريبي.

### المنشأة: الفئة والسعة
- `BusinessProfile.category` و`BusinessProfile.capacity` (عدد عمال وَثْب في اليوم) يضبطهما المشرف وحده.
- عند انضمام المنشأة لبرنامج: `ProgrammeBusiness.weekly_cap = capacity × operating_days_per_week`.
- يستعمل الدفتر هذا السقف الأسبوعي للمنشأة إن وُجد، وإلا السقف العام للبرنامج كما اليوم.
- يبقى الشرط القائم: لا تكون المنشأة في برنامجين متداخلَي التواريخ.

### ربط فرص العمل المنشورة بالبرنامج
- **عند انضمام منشأة، أو تغيير تواريخ برنامج قبل بدايته:**
  - تُربط فرص المنشأة المنشورة التي يقع تاريخها داخل البرنامج ولم يتقدّم لها أحد بعد.
  - تُفك الفرص التي خرج تاريخها منه.
  - الفرص التي لها متقدّمون تبقى كما هي.
- **عند مغادرة منشأة:** تُفك فرصها في البرنامج المؤرخة بعد يوم المغادرة إن لم يُقبل فيها عامل. الفرصة التي فيها عامل مقبول تبقى مدعومة حتى تنتهي مهمتها.
- **سجل التدقيق:** كل ربط (`job_programme_linked`) وكل فك (`job_programme_unlinked`) يُسجَّل مع السبب: `business_joined`، أو `programme_dates_changed`، أو `business_left`.

## واجهة المشرف (`/api/v1/admin/`، دور ADMIN فقط)

| الطلب | الوصف |
|---|---|
| `GET/POST institutions/` | الجهات. الإنشاء: `{"name", "kind", "notes"?}` |
| `GET institutions/<id>/` | الجهة وأعضاؤها وبرامجها |
| `POST institutions/<id>/members/` | `{"name", "email", "role": "MANAGER" أو "ME" أو "FINANCE", "language": "ar" أو "en"}`، ويعيد رابطًا لمرة واحدة صالحًا ٤٨ ساعة |
| `POST institutions/<id>/members/<mid>/new-link/` | رابط جديد، ويبطل أي رابط سابق لم يُستعمل |
| `PATCH businesses/<id>/programme-profile/` | `{"category"?, "capacity"?}` |
| `GET/POST programmes/` | البرامج (`?institution=<id>` اختياري) وإنشاء برنامج بسيط |
| `GET/PATCH programmes/<id>/` | قبل البداية يتغيّر أي حقل. بعدها فقط تاريخ نهاية أبعد وميزانية أكبر. |
| `GET programmes/suggested-businesses/?category=&start_date=&end_date=` | القائمة نفسها قبل وجود البرنامج (خطوة «المنشآت» في «برنامج جديد») |
| `GET programmes/<id>/suggested-businesses/` | منشآت موثّقة من فئة البرنامج، لها سعة، وليست في برنامج متداخل. الأقل أيامًا مدعومة موثّقة في آخر ٣٠ يومًا أولًا. |
| `POST programmes/<id>/businesses/` | `{"business_ids": [..], "joined_on"?}`، الكل أو لا شيء. تاريخ الانضمام الافتراضي = بداية البرنامج. |
| `POST programmes/<id>/businesses/<pb_id>/leave/` | `{"left_on"?}`، الافتراضي اليوم |
| `GET programmes/<id>/summary/` | أرقام لوحة `/org/` نفسها |

**مثال: إنشاء برنامج**
```
POST /api/v1/admin/programmes/
{"name": "برنامج المخابز", "institution": 7, "category": "FOOD",
 "start_date": "2027-01-02", "end_date": "2027-01-29",
 "reference_daily_wage": 4000, "support_per_day": 2000, "support_budget": 1000000}

201
{"id": 12, "name": "برنامج المخابز",
 "institution": {"id": 7, "name": "جمعية مثال", "kind": "ASSOCIATION", "kind_display": "جمعية", "notes": ""},
 "funding_path": "INSTITUTION_INDIRECT", "category": "FOOD", "category_display": "مطاعم ومطابخ",
 "start_date": "2027-01-02", "end_date": "2027-01-29", "stage": "BEFORE_START", "stage_display": "قبل البدء",
 "reference_daily_wage": {"amount": 4000, "display": "٤٠ ₪"},
 "support_per_day": {"amount": 2000, "display": "٢٠ ₪"},
 "support_cap_per_day": {"amount": 2000, "display": "٢٠ ₪"},
 "operating_days_per_week": 6, "support_budget": {"amount": 1000000, "display": "١٠٠٠٠ ₪"},
 "eligibility": "OPEN", "share_payment_method": "تعويض أسبوعي للمنشأة من قناة المؤسسة",
 "worker_visibility": "pseudonymised", "mou_signed": false, "data_sharing_signed": false, "businesses": []}
```

أخطاء التحقق تأتي بـ`400` هكذا: `{"detail": "تحقق من البيانات.", "errors": {"support_per_day": ["حصة الدعم لليوم لا تزيد على الأجر اليومي المرجعي."]}}`.

**مثال: عضو جديد**
```
POST /api/v1/admin/institutions/7/members/
{"name": "مديرة البرنامج", "email": "lead@example.org", "role": "MANAGER"}

201
{"member": {"id": 3, "name": "مديرة البرنامج", "email": "lead@example.org", "role": "MANAGER", …},
 "set_password_link": "https://…/org/set-password/<uid>/<token>/", "link_valid_hours": 48}
```

**مثال: المنشآت المقترحة**
```
GET /api/v1/admin/programmes/12/suggested-businesses/
200 [{"id": 41, "name": "مخبز مثال", "capacity": 1, "supported_days_30": 0, "is_test": false}, …]
```

## ملف الدفع لدور FINANCE (`programmes/payout.py`)
لبرامج تدفعها المؤسسة بنفسها (المساران ٢ و٣، `payer_is_institution`). برامج الصندوق يدفعها وَثْب يوميًا. ومسار «وثب بيدفع عنكم» القادم لن يغيّر إلا جواب `payer_is_institution`.
- **التنزيل:** «تنزيل ملف الدفع (CSV)» في صفحة «الكشوف»، لدور FINANCE فقط (`/org/statements/payments.csv?week=`).
- **الأسطر:** ما فيه مستحق ولم يُدفع من الأسبوع، سطر لكل منشأة.
- **الأعمدة:** `statement_reference` (`WTHB-P<البرنامج>-<بداية الأسبوع>-B<المنشأة>`)، و`programme`، و`week_start`، و`week_end`، و`business_id`، و`business`، و`amount_ils`، و`wallet`، و`wallet_provider`، و`status`.
  - `status` قيمه: `ready`، أو `no_consent`، أو `no_wallet`.
  - المحفظة مكتوبة `="0599123456"`، فيبقى الصفر الأول في Excel ويُنسخ الرقم كما هو. والنص الذي يبدأ بـ`=` أو `+` أو `-` أو `@` يُسبق بـ`'` (`docs/SECURITY.md`).
  - لا اسم عامل ولا هاتفه ولا محفظته ولا عدد العمال.
- **المحفظة** هي `support_wallet` للمنشأة، ولا تظهر إلا إن وافقت المنشأة على مشاركتها مع مؤسسة هذا البرنامج.
  - يسجّل المشرف الموافقة عنها من الآيفون (صفحة البرنامج ← المنشأة)، مع ملاحظة إلزامية عن طريقة الموافقة، مثل «وافق بالتلفون يوم كذا».
  - ويستطيع سحبها.
  - كلاهما في سجل التدقيق دون المحفظة.
  - الطلبات: `POST /api/v1/admin/programmes/<id>/businesses/<pb_id>/payout-consent/` `{"note"}` و`…/payout-consent/withdraw/`.
  - تظهر في `membership_json` تحت `payout_wallet_consent` (`{"at", "note"}` أو `null`).
- **التحويل:** في غزة لا دفع جماعي، فيبقى تسجيل الدفع رقمًا لكل سطر كما هو.

## واجهة الجهة (`/api/v1/org/`، دور INSTITUTION فقط)

| الطلب | MANAGER | ME | FINANCE |
|---|---|---|---|
| `POST auth/login/` `{"email", "password"}` | ✓ | ✓ | ✓ |
| `POST auth/refresh/` `{"refresh"}` و`POST auth/logout/` `{"refresh"}` | ✓ | ✓ | ✓ |
| `GET me/` | ✓ | ✓ | ✓ |
| `GET programmes/<id>/summary/` | ✓ | ✓ | ✓ |
| `GET programmes/<id>/businesses/` | ✓ | ✓ | — |
| `GET programmes/<id>/days/?week=&business=&status=&page=` | ✓ | ✓ | — |
| `GET programmes/<id>/statements/?week=` | ✓ | — | ✓ |
| `GET programmes/<id>/reports/?month=YYYY-MM-01` | ✓ | ✓ | ✓ |
| `POST statement-lines/<id>/payment/` `{"reference"}` | — | — | ✓ |

- **الدخول:**
  - يعيد زوج JWT مع بيانات `me`.
  - خمس محاولات فاشلة خلال ١٥ دقيقة (للبريد أو للعنوان) تقفل الدخول ١٥ دقيقة (`429`).
  - العدّاد مشترك مع دخول `/org/` في الويب، وكل محاولة في سجل التدقيق.
- **رمز التحديث للجهات:** يعيش ٢٤ ساعة، ويتجدد مع كل تدوير، والقديم يُدرج في القائمة السوداء. الأدوار الأخرى كما هي (٧ أيام).
- **التقارير:** تفتح افتراضيًا على آخر شهر فيه أيام في البرنامج، لا الشهر الجاري، في الويب والواجهة. فيها التقرير الشهري، والتقرير النهائي بعد انتهاء البرنامج.
- **حدود الحساب:** رمز الجهة يُرفض (`403`) في كل مسار آخر من الواجهة، أي في أقسام العامل والمنشأة والمشرف في التطبيقات. وأي دور آخر يُرفض (`403`) هنا.
- **برنامج جهة أخرى** يعطي `404`.
- **فلاتر `status` للأيام:** `WORKER_ACK`، `ADMIN_PHONE`، `DISPUTE_RESOLVED`، `AWAITING_ACK`، `OPEN_DISPUTE`. الأحدث أولًا، و٥٠ في الصفحة.
- **معرّف سطر الكشف:** `<برنامج>-<YYYYMMDD لسبت الأسبوع>-<منشأة>`، مثل `3-20261128-17`.
  - السبب: السطر يُحسب حيًّا ولا يُخزَّن إلا عند الدفع، فيلزم معرّف قبل ذلك.
  - `statement_line_id` هو رقم السطر المخزّن بعد الدفع.
- **الدفعة:**
  - بمبلغ مستحق السطر بالضبط، عبر خدمة صفحة الويب نفسها (`ledger.record_payment`)، وتُشعَر المنشأة لتؤكّدها.
  - رموز الأخطاء: `reference_required` و`nothing_due` (`400`)، `no_line` (`404`)، `already_paid` (`409`).

**مثال: الدخول**
```
POST /api/v1/org/auth/login/
{"email": "lead@example.org", "password": "…"}

200
{"access": "…", "refresh": "…",
 "member": {"id": 3, "name": "مديرة البرنامج", "email": "lead@example.org", "role": "MANAGER",
            "role_display": "مدير البرنامج", "language": "ar"},
 "institution": {"id": 7, "name": "جمعية مثال", "kind": "ASSOCIATION", "kind_display": "جمعية"},
 "programmes": [{"id": 12, "name": "برنامج المخابز", "stage": "RUNNING", "start_date": "2027-01-02",
                 "end_date": "2027-01-29", "category": "FOOD", "funding_path": "INSTITUTION_INDIRECT",
                 "eligibility": "OPEN"}]}
```

**مثال: الملخّص** (أرقام البيانات التجريبية)
```
GET /api/v1/org/programmes/12/summary/
200
{"programme": {"id": 12, "name": "برنامج المخابز"}, "programme_id": 12, "stage": "ENDED",
 "week_number": 4, "weeks_total": 4,
 "days": {"total": 113, "verified": 104, "other_proof": 5,
          "other_by_proof": {"ADMIN_PHONE": 3, "DISPUTE_RESOLVED": 2},
          "pending": 4, "awaiting_ack": 2, "open_dispute": 2},
 "wages_paid": {"amount": 436000, "display": "٤٣٦٠ ₪"},
 "workers": {"listed": 24, "worked": 24, "min_days": 4, "max_days": 5},
 "businesses": {"active": 6, "participating": 6},
 "support_due": {"amount": 208000, "display": "٢٠٨٠ ₪"},
 "support_paid": {"amount": 156000, "display": "١٥٦٠ ₪"},
 "budget": {"amount": 1800000, "display": "١٨٠٠٠ ₪", "used": {"amount": 208000, "display": "٢٠٨٠ ₪"},
            "percent": 11},
 "weeks": [{"number": 1, "start": "2026-11-07", "end": "2026-11-13", "verified_days": 27}, …],
 "attention": {"open_disputes": 2, "unpaid_lines": 6, "unconfirmed_payments": 2, "not_received": 0,
               "awaiting_ack": 2, "budget_percent": 11}}
```

**مثال: يوم من سجل الأيام**
```
{"date": "2026-11-28", "week_number": 4, "business_id": 17, "business": "مشتل مثال",
 "worker_pseudonym": 12, "worker": "عامل ١٢", "wage": {"amount": 4000, "display": "٤٠ ₪"},
 "support": null, "kind": "PENDING", "proof_level": "", "pending_reason": "OPEN_DISPUTE",
 "status_display": "اعتراض مفتوح"}
```

**مثال: تسجيل دفعة (المالية)**
```
POST /api/v1/org/statement-lines/12-20270123-17/payment/
{"reference": "TRF-0001"}

201
{"id": "12-20270123-17", "statement_line_id": 55, "week_number": 4, "business": "مشتل مثال",
 "verified_days": 3, "amount_due": {"amount": 6000, "display": "٦٠ ₪"}, "status": "PENDING",
 "payment": {"amount": {"amount": 6000, "display": "٦٠ ₪"}, "reference": "TRF-0001", …}, "can_pay": false, …}
```

## في تطبيق الآيفون: «أدوات الإدارة» > «المؤسسات والبرامج»
- **المؤسسات:**
  - القائمة و«مؤسسة جديدة».
  - صفحة المؤسسة: الأعضاء و«عضو جديد».
  - رابط الدخول لمرة واحدة يظهر مرة واحدة مع زر مشاركة، ولا يُحفظ.
  - زر «رابط جديد» يبطل الرابط السابق.
  - برامج المؤسسة.
- **البرامج:**
  - القائمة بالمرحلة («قبل البدء» / «جارٍ» / «منتهٍ»).
  - «برنامج جديد» في أربع خطوات: الأساس، والمدة والمال، والمنشآت المقترحة مع سقفها الأسبوعي، والمراجعة. المبالغ تُكتب بالشيكل وتُرسل بالأغورة.
- **صفحة البرنامج:**
  - التفاصيل والتعديل، والحقول المقفلة بعد البداية معطّلة.
  - المنشآت: إضافة من الاقتراحات، و«إنهاء المشاركة».
  - الملخّص.
  - «محاكاة أسبوع (عرض)» على الخادم التجريبي فقط.
- **صفحة المنشأة عند المشرف:** «فئة المنشأة وقدرتها».
- **اختبارات الوحدة** (`ios/WathbTests`) تعمل على الآيفون الموصول مستضافة في نسخة Demo.

## خدمة العرض بيئة اختبار لتطبيق الآيفون
خدمة العرض (`yawmiyati.settings.demo`، قاعدة SQLite يملؤها `build_demo.sh`) تخدم واجهة الجوال `/api/v1/` إلى جانب `/org/`.

- **ما يبقى مغلقًا:** لوحة Django وصفحات المراقب (404)، والإشعارات (مطفأة). كل رد يحمل `noindex`.
- **`/api/v1/app/config/`** يضيف `"demo_mode": true` في هذه الخدمة وحدها.
- **دخول التطبيق من متغيرات البيئة:**
  - `DEMO_ADMIN_PHONE` / `DEMO_ADMIN_PASSWORD`: مشرف تجريبي.
  - `DEMO_BUSINESS_PHONE` / `DEMO_BUSINESS_PASSWORD`: «مخبز السنابل».
  - `DEMO_WORKER_PHONE` / `DEMO_WORKER_PASSWORD`: عامل من الـ٢٤، كل أيامه مُقرّة، فلا تتغيّر أرقام اللوحة.
  - الأرقام جوال فلسطيني (`0599xxxxxx` أو `0569xxxxxx` أو `+970599xxxxxx`)، وكلمات المرور ١٢ حرفًا فأكثر.
- **المنشآت:**
  - للمنشآت الست فئة وسعة تُضبطان بعد الانضمام، فلا يتغيّر سقفها الأسبوعي ولا الأرقام.
  - أربع منشآت بناء موثّقة خارج أي برنامج (سعة ٣ و٥ و٨ و١٠) لتمتلئ قائمة الاقتراحات.
- **`POST /api/v1/admin/demo/simulate-week/`** `{"programme": <id>, "week"?: "YYYY-MM-DD"}`، للمشرف وفي `DEMO_MODE` فقط (`403` خارجها):
  - ينشئ أسبوعًا من المهام المقبولة والأجور المُقرّة للمنشآت التجريبية في البرنامج، حتى سعة كل منشأة في اليوم وضمن سقفها الأسبوعي.
  - أيام التشغيل أول `operating_days_per_week` يومًا من السبت: ٦ = من السبت إلى الخميس.
  - العمال تجريبيون، ويُضاف «عامل محاكاة N» عند الحاجة في برامج `OPEN`.
  - يُسجَّل في سجل التدقيق (`demo_week_simulated`).
  - بلا `week`: أقدم أسبوع بدأ ولم تُسجَّل فيه أيام. ليرى المشرف أيامًا محاكاة، ينشئ برنامجًا يبدأ في تاريخ مضى.
- **نسخة الآيفون `Demo`** (إعداد XcodeGen):
  - الخادم `https://wathb.onrender.com/api/v1/`.
  - المعرّف `com.wathb.app.demo` والاسم «وَثْب تجريبي»، فتُثبَّت بجانب التطبيق الحقيقي.
  - شريط «نسخة تجريبية - بيانات عرض» فوق كل شاشة، ومهلة طلب ٦٠ ثانية.
  - إعداد `Release` لم يتغيّر.

## الترحيلات
- `programmes 0005_payout_wallet_consent`: `ProgrammeBusiness.payout_wallet_consent_at` و`_by` و`_note`. كلها اختيارية، والملاحظة بقيمة افتراضية فارغة في قاعدة البيانات.
- `programmes 0002_simple_programmes`:
  - حقول البرنامج: `funding_path`، و`category`، و`operating_days_per_week`، و`eligibility` (`LIST` للموجود و`OPEN` للجديد).
  - `ProgrammeBusiness.weekly_cap`.
  - نوع الجهة `WATHB_FUND`.
- `accounts 0013_business_programme_profile`: `BusinessProfile.category` و`capacity`.
- `programmes 0003_pseudonyms_and_links`:
  - `EligibleWorker.via_task`.
  - `InstitutionMember.link_issued_at`: جزء من رمز الرابط، فإصدار رابط جديد يبطل السابق.

## الاختبارات
- `programmes/tests/test_simple_programmes.py`: التحقق، وقاعدة المسار مع نوع الجهة، والمرحلة، و`OPEN` مقابل `LIST`، والسقف الأسبوعي للمنشأة.
- `programmes/tests/test_followups.py`:
  - الأسماء المستعارة في `OPEN`.
  - ربط الفرص وفكّها عند الانضمام وتغيير التواريخ والمغادرة.
  - عمر رمز التحديث، وشهر التقارير، والرابط الواحد الصالح.
- `programmes/tests/test_programme_apis.py`:
  - صلاحيات كل طلب لكل دور (المشرف، وأدوار الجهة الثلاثة، والعامل، والمنشأة، والمراقب، ومن دون دخول).
  - الملخّص مطابق للوحة، والأيام والفلاتر، والكشوف والدفعة.
  - قفل الدخول، ومنه المشترك مع الويب.
  - الخصوصية، والرابط لمرة واحدة خارج السجلات.
  - التحقق، والتعديل قبل البداية وبعدها، والمنشآت المقترحة، والانضمام والمغادرة، وملف المنشأة.

## ما بقي مفتوحًا
- حوض صندوق وَثْب ونصابه الأسبوعي (مسار `FUND`)، في مهمة لاحقة.
- نصوص `share_payment_method` الافتراضية لمساري `INSTITUTION_DIRECT` و`FUND` مؤقتة.
