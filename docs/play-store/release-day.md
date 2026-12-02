# يوم الإصدار على Google Play — 1.1.0 (versionCode 6)

النسخة الأولى على Google Play (اختبار مغلق). الخادم جاهز ومنشور، ولا يتغيّر شيء على المستخدمين الحاليين حتى تغيّر أنت متغيّرات Render أدناه.

## قبل الرفع
1. أنشئ حسابَي المراجعة مرة واحدة: `docs/play-store/review-accounts.md`، وضع بياناتهما في Play Console ← App content ← App access.
2. املأ نموذج Data safety من `docs/play-store/data-safety-audit.md` (قسم 8، وقائمة VERIFY في قسم 10).
3. رابط حذف الحساب: https://wathb.quotefather.com/delete-account/ — وسياسة الخصوصية: https://wathb.quotefather.com/privacy/
4. لقطات المتجر: `docs/play-store/screenshots/` (6 صور، 1080×1920).
5. ارفع `wathb-1.1.0-vc6.aab` (موقّع بمفتاح الرفع الحالي؛ Google يولّد مفتاح توقيع التطبيق — Play App Signing).

## بعد أن يصل المختبرون إلى النسخة عبر Play (وليس قبل)
في Render ← خدمة `wathb-api2` ← Environment، معًا وفي خطوة واحدة:

| المتغيّر | القيمة | الأثر |
|---|---|---|
| `APP_MIN_SUPPORTED_VERSION_CODE` | `6` | النسخ القديمة (حتى 5) ترى «يجب تحديث التطبيق» ويفتح الزر Google Play |
| `APP_LATEST_VERSION_CODE` | `6` | شريط «يتوفر إصدار جديد» لمن لم يحدّث |
| `CONSENT_REQUIRED_VERSION` | `2` | كل عامل ومنشأة لم يوافق على v2 يرى الموافقة الجديدة (18+ وسياسة الخصوصية) قبل أي شيء؛ والتسجيل يحتاج v2 |

**انتبه:** رفع `APP_MIN_SUPPORTED_VERSION_CODE` يقفل التطبيق على من لا يصل إلى النسخة عبر Play. كل مختبر يجب أن يكون مضافًا إلى الاختبار المغلق ويرى التطبيق في Play أولًا. تطبيق الآيفون (البناء الحالي) يدعم موافقة v2 أصلًا.
