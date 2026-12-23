# دمج `feature/programmes-ios` ونشره في الإنتاج

الإنتاج اليوم:
- **الخدمة:** `wathb-api` (https://wathb-api2.onrender.com)، خطة Starter (0.5 CPU، 512 MB)، المجلد `backend`، منطقة oregon.
- **النشر:** تلقائي من `main`. الكود الحي `151acd6`، و`main` على `e331008`؛ الفرق بينهما commitا iOS فقط.
- **قاعدة البيانات:** `wathb-db2`، PostgreSQL 18، Basic-256mb، واستعادة لحظية (PITR) لثلاثة أيام.

الدمج نظيف: `main` سلف مباشر للفرع.

## ١. ما يصل المستخدمين الحاليين
اختبارات `yawmiyati/tests/test_app_contract.py` تستدعي الخادم بطلبات Android 1.2.0 (versionCode 7) وiOS 1.0.1 (com.wathb.app) نفسها، من مصادرهما في `main`. وتتحقق أن كل حقل يحتاجه التطبيقان موجود وغير فارغ وبالنوع الصحيح.

| التغيير | ماذا يفعل | Android الحالي | iOS الحالي |
|---|---|---|---|
| `TOKEN_REFRESH_SERIALIZER` (`programmes.tokens`) | يمدّد رمز التحديث ٢٤ ساعة لحسابات المؤسسات فقط. للبقية ٧ أيام كما اليوم، والرد نفسه `{access, refresh}` | يعمل | يعمل |
| `InstitutionEmailBackend` في `AUTHENTICATION_BACKENDS` | دخول المؤسسات بالبريد في `/org/` فقط. دخول التطبيقات بالهاتف لا يمرّ به | يعمل | يعمل |
| `InstitutionAccessMiddleware` | يقيّد جلسات ويب دورها INSTITUTION. طلبات التطبيقات (JWT) لا تمرّ به. ورمز مؤسسة يُرفض (403) في كل مسار للتطبيقات | يعمل | يعمل |
| أنواع إشعارات جديدة (`SUPPORT_PAYMENT_RECORDED`، `FUND_WEEK_ACTIVATED`، `SUPPORTED_OPPORTUNITIES`، `DAILY_SUPPORT_PAID`، `WORKER_ABSENCE`) | قيم نصية جديدة، بلا تغيير في شكل الإشعار | Android يقرأ النوع نصًا ولا يستعمله. والضغط على إشعار غير معروف يفتح قائمة الإشعارات | iOS لا يقرأ النوع أصلًا |
| ربط الفرصة بالبرنامج (`JobListing.programme`، يُحدَّد عند النشر) | يبقى فارغًا ما لم تكن المنشأة في برنامج. لا برامج في الإنتاج بعد | يعمل. حقل `programme_note` الجديد يتجاهله Gson | يعمل. Decodable يتجاهل الحقل |
| تصفية فرص العامل (`worker_programme_filter`) | فرص برامج LIST لا يراها إلا من في القائمة. فرص بلا برنامج كما هي | يعمل | يعمل |
| ترتيب المتقدمين (الأيام المدفوعة هذا الشهر) | يتغيّر الترتيب فقط | يعمل | يعمل |
| حقل `proof_level` في الأجر، وترحيل `wages 0007` | حقل إضافي يتجاهله التطبيقان. الترحيل يملأ مستوى الإثبات للأجور المدفوعة الموجودة | يعمل | يعمل |
| الاعتراضات: العامل يرى اعتراضات المنشأة على مهامه | عناصر أكثر في القائمة نفسها، بالشكل نفسه | يعمل | يعمل |
| `/api/v1/app/config/` | يشغّل فحص الصندوق المتأخر عند الطلب، ويتجاوز أي خطأ فيه دون أن يمسّ الرد. لا يضيف `demo_mode` في الإنتاج | يعمل | يعمل |
| مسارات جديدة | `/org/`، و`/donor/`، و`/hooks/chuffed/`، و`/api/v1/org/`، و`/api/v1/admin/{institutions,programmes,fund,demo}/…` | لا يستعملها | تطبيق المشرف الجديد فقط |

## ٢. التجربة على نسخة الإنتاج
النتائج في وصف الـPR. السكربت يعمل محليًا فقط: يستعيد نسخة التصدير في PostgreSQL 18 محلي، ويشغّل `migrate` بكود الفرع، ويطبع أعدادًا وأوقاتًا فقط، دون أي صف.

على تصدير 8 ديسمبر 2026:
- طُبّقت ١٨ ترحيلة في ٣٫٥ ثوانٍ، دون أخطاء.
- `/api/v1/health/` بعدها: `db: true`، `migrations: ok`.
- النسختان الحاليتان من التطبيقين (أندرويد على المحاكي، وiOS على السميوليتر) دخلتا وفتحتا كل التبويبات، وكل الردود 200.

الترحيلات قصيرة. مع ذلك، الخادم القديم يعمل أثناءها على قاعدة تتغيّر، فالأسلم أن يكون النشر في وقت هادئ.

## ٣. متغيرات البيئة
**لم يتغيّر شرط التشغيل:** `production.py` ما زال يطلب `DJANGO_SECRET_KEY` و`DJANGO_ALLOWED_HOSTS` و`CORS_ALLOWED_ORIGINS` و`NATIONAL_ID_HMAC_KEY`. لا متغير جديد يمنع الخادم من العمل.

| المتغير | متى يلزم | الصيغة | إن غاب |
|---|---|---|---|
| `PUBLIC_BASE_URL` | قبل أول تبرع حقيقي | `https://wathb-api2.onrender.com` (أو النطاق الذي تُخدم منه `/donor/`) | رسائل المتبرعين تحمل رابطًا نسبيًا `/donor/` |
| `DONOR_REF_HASH_KEY` | قبل أول تبرع حقيقي، ولا يُغيَّر بعده | سلسلة عشوائية طويلة | تسجيل التبرع يفشل (الـwebhook يرد 500 ويعيد Chuffed المحاولة) |
| `CHUFFED_WEBHOOK_SECRET` | حين يُعدّ الـwebhook على Chuffed | Chuffed لا يُصدره: تولّده أنت بالأمر أدناه، وتكتب القيمة نفسها في حقل **Signing secret** عند إضافة الـwebhook على Chuffed وفي Render | `/hooks/chuffed/` يرد 503 |
| `ELIGIBILITY_HASH_KEY` | قبل أول رفع لقائمة مؤسسة (برامج LIST)، ولا يُغيَّر بعده | سلسلة عشوائية طويلة | رفع القائمة يفشل برسالة |
| `OBSERVER_BASE_URL` (موجود) | روابط تعيين كلمة المرور لأعضاء المؤسسات | `https://wathb-api2.onrender.com` (الافتراضي) | — |
| `WAGE_WALLET_CHOICE_ENABLED` | يوم إصدار «محفظة استلام الأجر» فقط، بعد تحديث التطبيقات (`docs/play-store/release-day.md`) | `true` / `false` | الافتراضي `false`: لا اختيار، والأجر على Jawwal Pay بالرقم المسجّل |
| `WATHB_PAYS_ENABLED` | يوم إصدار «وَثْب يدفع عنكم»، بعد رفع الحدّين الأدنيين (`docs/play-store/release-day.md`) | `true` / `false` | الافتراضي `false`: يرفض الخادم `payer=WATHB` |
| `ORG_SAMPLE_URL` | حين يُفتح للمؤسسات المثال التجريبي على خدمة العرض | رابط `/org/sample/` على خدمة العرض (`yawmiyati.settings.demo`) | فارغ (الافتراضي): لا أثر للمثال في صفحة «البداية» ولا في القائمة |
| `ORG_CONTACT_NAME` و`ORG_CONTACT_PHONE` | حين نريد سطر التواصل في صفحة «البداية» | اسم، ورقم هاتف كما يُعرض | أيٌّ منهما فارغ (الافتراضي): لا سطر تواصل |
| `IOS_MIN_SUPPORTED_BUILD` | يوم إصدار نسخة آيفون يجب أن يحدّث إليها الجميع | رقم البناء (CFBundleVersion) | الافتراضي `0`: لا إلزام |
| `IOS_APP_STORE_URL` | حين توجد صفحة App Store | رابط | فارغ: شاشة التحديث بلا زر |
| `RECONCILIATION_WAGE_HOURS` | لا يلزم | عدد ساعات | الافتراضي `24`: الأجر المعلن غير المؤكد بعده يظهر في المطابقة وفي «الأجور المتأخرة» (`docs/RECONCILIATION.md`) |
| `RECONCILIATION_SUPPORT_DAYS` | لا يلزم | عدد أيام | الافتراضي `3`: دفعة الدعم غير المؤكدة بعده تظهر في المطابقة |
| `TRUSTED_PROXY_HOPS` | لا يلزم إن صحّ الافتراضي (انظر أدناه) | عدد صحيح: كم مدخلًا من يمين X-Forwarded-For أضافه وكلاء Render | الافتراضي ١: آخر مدخل، الذي يضيفه وكيل Render |

**عنوان العميل (`yawmiyati/request_ip.py`):** دالة واحدة لكل سجلات التدقيق والحدود لكل عنوان (قفل دخول المتبرّع، وحد رموز SMS، وحد محاولات الدخول، وقفل دخول المؤسسات والمراقبين). تأخذ المدخل رقم `TRUSTED_PROXY_HOPS` من يمين X-Forwarded-For، لا أول مدخل: أول مدخل يكتبه العميل كما يشاء.
- **وثائق Render لا تذكر** X-Forwarded-For ولا أي ترويسة لعنوان العميل (لا True-Client-IP ولا CF-Connecting-IP). تقول فقط إن موازن الحمل ينهي TLS ويمرّر الطلب إلى الخدمة، وإن حماية DDoS عبر Cloudflare «خلف الكواليس». فعدد الوكلاء غير موثّق، والافتراضي ١ هو الآمن: لا يمكن خداعه ما دام وكيل Render يضيف إلى اليمين.
- **التحقق بعد النشر، مرة واحدة**، من Terminal عندك (القيمة تبقى في Terminal):
  ```
  read -s TOKEN   # رمز دخول المشرف (access token)، يُلصق ولا يظهر
  curl -s -H "Authorization: Bearer $TOKEN" -H "X-Forwarded-For: 203.0.113.9" https://wathb-api2.onrender.com/api/v1/admin/request-ip/
  ```
  - إن كان `client_ip` عنوانك أنت (قارنه بـ https://ifconfig.me): الافتراضي صحيح، ولا تضبط شيئًا.
  - إن كان عنوانًا ليس لك (عنوان Cloudflare مثلًا) وعنوانك قبله في `x_forwarded_for`: اضبط `TRUSTED_PROXY_HOPS` = ٢ وأعد التحقق.
  - إن كان `203.0.113.9`: الإعداد يثق بمدخل كتبه العميل، فأنقص العدد.

**التوليد**، في Terminal عندك، والقيمة تُلصق مباشرة في Render دون أن تمرّ بأحد:
```
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

**للعرض فقط، ويجب ألا يُضبط أي منها في الإنتاج:**
- `DEMO_ORG_*`، و`DEMO_FINANCE_*`، و`DEMO_ADMIN_*`، و`DEMO_BUSINESS_*`، و`DEMO_WORKER_*`، و`DEMO_DONOR_*`، و`DEMO_PROGRAMME_NAME`، و`DEMO_LOCAL_PREVIEW`، و`ALLOW_DEMO_SEED`.
- على خدمة العرض وحدها: `ORG_ACCOUNT_URL` (الافتراضي `https://app.wathb.quotefather.com`): رابط «الرجوع إلى حسابكم» في المثال التجريبي (`/org/sample/`)، يُضاف إليه `/org/`. و`DEMO_EXTRA_HOSTS`: أسماء أخرى تجيب عليها خدمة العرض، مفصولة بفواصل (مثل `demo.wathb.quotefather.com`)، تُضاف إلى `ALLOWED_HOSTS`.
- `DJANGO_SETTINGS_MODULE` يبقى `yawmiyati.settings.production`، لا `yawmiyati.settings.demo`.
- أمر البناء يبقى `bash build.sh`، لا `build_demo.sh`.
- الحمايات قائمة: `seed_org_demo` لا يعمل إلا مع `DEMO_MODE`، و`seed_institution_demo` يرفض في الإنتاج، وطلبات العرض (`simulate-*`، و`settle-now`، واختيار أسبوع الفحص) ترد 403 في الإنتاج.

## ٤. عدد عمال gunicorn على 512 MB
- **القياس محليًا بكود الفرع، بعد تحميل كل الوحدات:** نحو ٥٩ MB لكل عامل، ونحو ٢١ MB للعملية الرئيسية. على Linux قد يصل العامل إلى ٨٠–٩٠ MB.
- **التوصية:** `--workers 2` (نحو ٢٠٠ MB)، مع هامش واسع لـ٥١٢ MB. ثلاثة عمال تتسع أيضًا، لكن 0.5 CPU لا يستفيد منها.
- **أمر التشغيل:** `gunicorn yawmiyati.wsgi:application --workers 2 --timeout 60`

## ٥. ملفات إثبات الدفع (`wages.PaymentEvidence`)
**اليوم:** `PAYMENT_EVIDENCE_ENABLED = False` في الكود، فالرفع والتنزيل يردّان 410 ولا يُكتب أي ملف. الـDisk ليس شرطًا لهذا الدمج، بل لإعادة تفعيل الإثبات لاحقًا. إعادة التفعيل تغيير في الكود نفسه.

**الخطة حين يُفعَّل:**
- **الإنشاء:** Render > `wathb-api` > Disks > Add Disk: الاسم `wathb-media`، و**Mount Path** `/var/data`، و**Size** 1 GB، وتزيد لاحقًا دون فقد.
- **المتغير:** `MEDIA_ROOT=/var/data/media`. الإعداد يقرأ `BASE_DIR / MEDIA_ROOT`، والمسار المطلق يتقدّم.
- **ما يتغيّر في النشر:**
  - خدمة لها Disk لا تنشر بلا توقف: Render يوقف النسخة القديمة قبل تشغيل الجديدة، فيتوقف الخادم بضع ثوانٍ مع كل نشر.
  - لا يمكن تشغيل أكثر من نسخة واحدة.
  - الـDisk غير متاح أثناء البناء، و`build.sh` لا يكتب فيه شيئًا.
  - Render يأخذ له لقطة يومية.

## ٦. فحص الأربعاء والتذكير اليومي: Cron Job على Render
New > Cron Job، من المستودع نفسه:
- **الاسم:** `wathb-fund-check`، والمنطقة oregon، والفرع `main`، و**Root Directory** `backend`.
- **Build Command:** `pip install -r requirements.txt`
- **Command:** `python manage.py run_fund_check`
- **Schedule:** `*/15 * * * *` بتوقيت UTC.
  - الأمر يقرر بنفسه ما حان: الفحص بعد الأربعاء ١٨:٠٠ بتوقيت غزة (بـ`zoneinfo`، فيصح صيفًا وشتاءً)، والتسوية، وتذكير المساء.
  - كل شيء مرة واحدة فقط، فتكرار التشغيل آمن.
- **المتغيرات:** نفس متغيرات `wathb-api`، والأسهل Environment Group مشتركة:
  - `DJANGO_SETTINGS_MODULE=yawmiyati.settings.production`.
  - `DJANGO_SECRET_KEY`، و`DB_NAME`، و`DB_USER`، و`DB_PASSWORD`، و`DB_HOST`، و`DB_PORT`، و`DB_SSLMODE`.
  - `DJANGO_ALLOWED_HOSTS`، و`CORS_ALLOWED_ORIGINS`، و`NATIONAL_ID_HMAC_KEY` (الإعدادات تطلبها).
  - `DONOR_REF_HASH_KEY`، و`ELIGIBILITY_HASH_KEY`، و`PUBLIC_BASE_URL`.
  - `GOOGLE_APPLICATION_CREDENTIALS` مع ملف Firebase نفسه (Secret File)، لتصل إشعارات التفعيل والتذكير على الجوال.
- **التشغيل عند الطلب** من `/api/v1/app/config/` يبقى احتياطًا.
- **لا يُشغَّل `migrate`** من الـCron Job أبدًا.

## ٧. خطوات النشر
**قبل الدمج:**
1. **نسخة احتياطية:** Render > `wathb-db2` > Recovery > **Export**، ثم نزّلها واحفظها. سجّل الساعة بالدقيقة (UTC)، لاستعادة PITR إلى ما قبل النشر.
2. **المتغيرات:** أضف `PUBLIC_BASE_URL` و`DONOR_REF_HASH_KEY` و`ELIGIBILITY_HASH_KEY` إلى `wathb-api` (و`CHUFFED_WEBHOOK_SECRET` حين تعدّ Chuffed). عند الحفظ اختر الحفظ دون نشر إن ظهر الخيار؛ وإلا فالنشر سيكون لـ`main` الحالي، وفرقه iOS فقط.
3. **أمر التشغيل:** إن لم يحدد عدد العمال، اجعله `gunicorn yawmiyati.wsgi:application --workers 2 --timeout 60`.
4. **أوقف النشر التلقائي:** `wathb-api` > Settings > Auto-Deploy: **Off**، ليكون النشر بيدك بعد الدمج.
5. **الـDisk:** لا يلزم الآن (انظر ٥).

**الدمج والنشر:**

6. ادمج الـPR في `main`.
7. `wathb-api` > Manual Deploy > **Deploy latest commit**. راقب السجل:
   - `pip install` ثم `collectstatic`.
   - `migrate`: كل سطر `Applying …` يجب أن ينتهي بـ`OK`، وقائمتها في وصف الـPR.
   - `ensure_admin`، ثم إقلاع gunicorn.
   - مدة الترحيلات في التجربة على نسخة الإنتاج في وصف الـPR.
8. افتح `https://wathb-api2.onrender.com/api/v1/health/`، والمطلوب: `"status": "ok"` و`"db": true` و`"migrations": "ok"`.
9. **اختبار سريع:** ادخل بحسابي اختبار (عامل ومنشأة) من تطبيق Android الحالي ومن iOS الحالي، وافتح قائمة الفرص والإشعارات.
10. أضف الـCron Job (انظر ٦). يحتاج الكود والترحيلات، فيأتي بعد النشر.
11. أعد Auto-Deploy إلى **On**.
12. **iOS:** ابنِ التطبيق الرسمي `com.wathb.app` من `main` وثبّته على الآيفون. من مجلد `ios/`، والآيفون موصول أو على الشبكة:
    ```
    git checkout main && git pull
    xcodegen generate
    xcodebuild -project Wathb.xcodeproj -scheme Wathb -configuration Release -destination 'id=00008101-000C35DE0188001E' -xcconfig Local.xcconfig -allowProvisioningUpdates -derivedDataPath build/release build
    xcrun devicectl device install app --device 34597D38-9EFB-535E-9426-6E7B8718A572 build/release/Build/Products/Release-iphoneos/Wathb.app
    ```

## ٨. التراجع
**مهم:** لا يكفي إرجاع الكود وحده بعد الترحيلات. الفرع يضيف أعمدة NOT NULL بلا قيمة افتراضية في قاعدة البيانات إلى جدولين موجودين:
- `accounts_businessprofile`: `category`، و`public_name_consent`، و`support_wallet`، و`support_wallet_provider`.
- `wages_wageobligation`: `proof_level`.

الكود القديم (`151acd6`) لا يكتبها، فيفشل عنده تسجيل منشأة جديدة وإنشاء أي أجر. جرّبناه على النسخة بعد الترحيل: إضافة منشأة بكود `main` ترد `IntegrityError` على `category`.

**الاستعادة اللحظية لا تعمل في المكان:** Render ينشئ قاعدة **جديدة** باسم تختاره، بالحالة في الدقيقة المطلوبة. القاعدة الأصلية تبقى تعمل كما هي، ولا تبديل تلقائي بينهما، فربط الخدمة بالجديدة خطوة يدوية. النافذة ثلاثة أيام على خطة Hobby (سبعة على Pro)، ولا تُستعاد دقيقة أقرب من عشر دقائق إلى الآن.

التراجع إذن للاثنين معًا:
1. **قاعدة البيانات:** `wathb-db2` > Recovery > **Point-in-time recovery**:
   - الوقت: الدقيقة التي سجّلتها في الخطوة ١.
   - الاسم: مثلًا `wathb-db2-restored`.
   - **Copy Existing Settings: Yes**، لتبقى الخطة نفسها.
   - انتظر حتى تصير الحالة **Available**، بعد *Recovery In Progress* ثم *Creating*.
2. **ربط الخدمة بها:**
   - افتح القاعدة الجديدة > **Connect** > **Internal**.
   - لها اتصال خاص بها، فانسخ منه أربع قيم إلى `wathb-api` > Environment:
     - **Hostname** إلى `DB_HOST`.
     - **Database** إلى `DB_NAME`.
     - **Username** إلى `DB_USER`.
     - **Password** إلى `DB_PASSWORD`.
   - `DB_PORT` يبقى `5432`، و`DB_SSLMODE` يبقى كما هو.
   - افعل الشيء نفسه في الـCron Job `wathb-fund-check` إن أُضيف، أو أوقفه (Suspend). إن كانت المتغيرات في Environment Group فعدّلها هناك مرة واحدة.
   - احفظ دون نشر إن ظهر الخيار، فالخطوة ٣ تعيد النشر.
3. **الكود:** `wathb-api` > Events > نشر `151acd6` > **Rollback**. يعيد تشغيل الخدمة بالمتغيرات الجديدة.
4. **التحقق:** `/api/v1/health/` يعرض `"db": true` و`"migrations": "ok"`، لأن القاعدة المستعادة على ترحيلات `151acd6`. ثم دخول عامل ومنشأة من التطبيق.
5. **القاعدة الأصلية:**
   - لا تحذفها قبل أن تتأكد أن كل شيء يعمل على الجديدة.
   - حذف قاعدة على Render يحذف نسخها الاحتياطية ونافذة الاستعادة معها.
   - أوقفها (Suspend) أولًا، ثم احذفها بعد أيام إن لم تحتج إليها.

ما يُكتب في القاعدة بين النشر والتراجع يضيع بالاستعادة اللحظية. لذلك قرار التراجع يُتخذ مبكرًا، والأفضل خلال دقائق من فحص الصحة.
