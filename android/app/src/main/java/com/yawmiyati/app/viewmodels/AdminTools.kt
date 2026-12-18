package com.yawmiyati.app.viewmodels

/**
 * The rows of «أدوات الإدارة», in the iOS order (AdminToolsView) with its titles and subtitles. A row whose screen is
 * not on Android yet stays hidden ([ported] false) rather than shown broken.
 */
enum class AdminTool(val title: String, val subtitle: String, val ported: Boolean) {
    // TODO(admin-parity): port InstitutionsProgrammesView, then set ported = true and route it in AdminMainScreen.
    INSTITUTIONS("المؤسسات والبرامج", "المؤسسات وأعضاؤها، والبرامج وتفويضها", false),
    // TODO(admin-parity): port FundHubView.
    FUND("صندوق وَثْب", "الحملات والتبرعات والتحويلات والأوعية", false),
    // TODO(admin-parity): port CategoriesView.
    CATEGORIES("القطاعات", "قطاعات فرص العمل: إضافة وتعديل وإيقاف", false),
    // TODO(admin-parity): port AppErrorsView.
    APP_ERRORS("أخطاء قراءة الردود", "ما لم تستطع التطبيقات قراءته من الخادم، بالرمز الذي يراه المستخدم", false),
    // TODO(admin-parity): «الرصيد المحجوز» (ReserveHubView).
    RESERVE("الرصيد المحجوز", "الأجور المستحقة، وتحويلات المنشآت، والإعادات، ومطابقة الحسابات", false),
    DISPUTES("الاعتراضات", "نزاعات الأجور، والأجور المتأخرة", true),
    // TODO(admin-parity): port ReconciliationView.
    RECONCILIATION("المطابقة الأسبوعية", "ما لم يتطابق من الأجور ودفعات الدعم", false),
    ANNOUNCEMENT("إرسال إشعار", "إشعار على جوالات المختبرين أو العمال أو المنشآت", true),
    // TODO(admin-parity): port SmsView.
    SMS("الرسائل النصية", "الرصيد وتقارير التسليم، ورسالة تجريبية", false),
    REPORTS("البلاغات", "بلاغات العمال والمنشآت", true),
    // iOS says «الدخول بـ Face ID»; on Android the same switch is «الدخول بالبصمة أو الوجه».
    ACCOUNT("حسابي", "الهاتف، الدخول بالبصمة أو الوجه، تسجيل الخروج", true);

    companion object {
        /** The rows shown, in order. */
        val visible: List<AdminTool> get() = entries.filter { it.ported }
    }
}
