package com.yawmiyati.app.viewmodels

import com.yawmiyati.app.data.api.JobListingResponse

/** Job filters shared by «فرص العمل» and the business details (same as iOS AdminJobFilter). */
enum class AdminJobFilter(val title: String, val statuses: List<String>) {
    ALL("الكل", emptyList()),
    ACTIVE("فعّالة", listOf("PUBLISHED", "FILLED", "IN_PROGRESS")),
    PUBLISHED("منشورة", listOf("PUBLISHED")),
    IN_PROGRESS("قيد التنفيذ", listOf("IN_PROGRESS")),
    COMPLETED("منتهية", listOf("COMPLETED")),
    DRAFTS("مسودات", listOf("DRAFT", "PENDING_REVIEW")),
    CANCELLED("ملغاة", listOf("CANCELLED"));

    /** The `?status=` value; null means every status. */
    val query: String? get() = statuses.takeIf { it.isNotEmpty() }?.joinToString(",")

    fun matches(job: JobListingResponse): Boolean = statuses.isEmpty() || job.status in statuses
}

val JobListingResponse.isDraft: Boolean get() = status == "DRAFT" || status == "PENDING_REVIEW"

/** Only the actions that change a business's current status: an approved business can only be suspended. */
object AdminBusinessActions {
    fun forStatus(status: String): List<Pair<String, String>> = when (status) {
        "APPROVED"  -> listOf("suspend" to "إيقاف المنشأة")
        "REJECTED"  -> listOf("approve" to "موافقة")
        "SUSPENDED" -> listOf("approve" to "إعادة التفعيل")
        else        -> listOf("approve" to "موافقة", "reject" to "رفض")
    }

    fun needsReason(action: String): Boolean = action != "approve"
}

/** The admin's words on a job (iOS AdminBusinessJobsView). */
object AdminJobLabels {
    /** «الدفع»: Wathb pays a reserved day in full; otherwise the business pays by Jawwal Pay the same day. */
    fun payment(job: JobListingResponse): String =
        if (job.support?.supported == true) "يدفعه وَثْب كاملًا من الرصيد المحجوز" else "عبر Jawwal Pay يوم العمل نفسه"
}

/** The admin's words after verifying or suspending a worker (iOS AdminWorkersView). */
object AdminWorkerLabels {
    fun actionDone(action: String) = if (action == "verify") "تم توثيق العامل" else "تم إيقاف العامل"
}
