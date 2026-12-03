package com.yawmiyati.app.data.moderation

/** A reason a user can give for a report (the server's fixed list, in its order). */
data class ReportReason(val value: String, val label: String)

object ReportRules {
    const val NOTE_MAX_LENGTH = 500

    val REASONS = listOf(
        ReportReason("OFFENSIVE", "محتوى مسيء أو غير لائق"),
        ReportReason("FAKE_OR_SCAM", "فرصة وهمية أو احتيال"),
        ReportReason("TERMS_MISMATCH", "شروط أو أجر يخالف ما اتُّفق عليه"),
        ReportReason("HARASSMENT", "تحرّش أو سلوك مسيء"),
        ReportReason("OTHER", "أخرى"),
    )

    const val RECEIVED = "وصل بلاغك، وسيراجعه فريق وَثْب."

    /** What the note field keeps while typing: never more than [NOTE_MAX_LENGTH] characters. */
    fun limitNote(text: String): String = text.take(NOTE_MAX_LENGTH)

    /** A reason from the list is required; the note is optional. */
    fun canSend(reason: String?, note: String): Boolean =
        REASONS.any { it.value == reason } && note.trim().length <= NOTE_MAX_LENGTH

    fun roleLabel(role: String?): String = when (role) {
        "BUSINESS" -> "منشأة"
        "WORKER" -> "عامل"
        "ADMIN" -> "إدارة"
        else -> "—"
    }
}

/** What the admin can do with a report (POST admin/reports/{id}/resolve/). */
enum class ReportAction(val value: String, val label: String) {
    DISMISS("dismiss", "رفض البلاغ"),
    CANCEL_JOB("cancel_job", "إلغاء الفرصة"),
    SUSPEND_BUSINESS("suspend_business", "إيقاف المنشأة"),
    DEACTIVATE_WORKER("deactivate_worker", "إيقاف العامل");

    companion object {
        fun fromValue(value: String?): ReportAction? = entries.firstOrNull { it.value == value }

        /** Only an open report has actions; the job and business ones for a JOB report, the worker one for a WORKER report. */
        fun offeredFor(status: String, targetType: String): List<ReportAction> = when {
            status != "OPEN" -> emptyList()
            targetType == "JOB" -> listOf(DISMISS, CANCEL_JOB, SUSPEND_BUSINESS)
            targetType == "WORKER" -> listOf(DISMISS, DEACTIVATE_WORKER)
            else -> listOf(DISMISS)
        }
    }
}
