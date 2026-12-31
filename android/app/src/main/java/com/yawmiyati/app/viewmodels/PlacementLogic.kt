package com.yawmiyati.app.viewmodels

import com.yawmiyati.app.data.api.AssignmentResponse
import com.yawmiyati.app.data.api.PeriodPayResponse
import com.yawmiyati.app.data.api.PlacementResponse
import com.yawmiyati.app.data.api.SeatResponse
import com.yawmiyati.app.data.api.WageObligationResponse
import com.yawmiyati.app.data.placements.isPlacementDay
import java.time.LocalDate

/**
 * The rules of «فرص العمل الممتدة» the screens apply (docs/PLACEMENTS.md, section 14), pure so the tests run on the
 * JVM; the same functions as iOS PlacementLogic.swift.
 */
object PlacementLogic {

    /** Arabic names of the Python weekdays the server uses (0 Monday .. 6 Sunday). */
    val WEEKDAYS = listOf(0 to "الاثنين", 1 to "الثلاثاء", 2 to "الأربعاء", 3 to "الخميس", 4 to "الجمعة", 5 to "السبت", 6 to "الأحد")
    /** Saturday to Friday, as the week is read in Gaza. */
    val WEEK_ORDER = listOf(5, 6, 0, 1, 2, 3, 4)

    fun weekdayNames(days: List<Int>): String =
        WEEK_ORDER.filter { it in days }.mapNotNull { d -> WEEKDAYS.firstOrNull { it.first == d }?.second }.joinToString("، ")

    /** «المهام»: the ordinary day tasks apart from the generated days of placement seats, so nobody is confused. */
    data class TaskSplit(val daily: List<AssignmentResponse>, val placement: List<AssignmentResponse>)

    fun splitTasks(assignments: List<AssignmentResponse>): TaskSplit {
        val (placement, daily) = assignments.partition { it.isPlacementDay }
        return TaskSplit(daily, placement)
    }

    /** «أجوري» / «الالتزامات المالية»: a generated day's wage is never shown day by day; its period card is. */
    fun dailyWages(wages: List<WageObligationResponse>, placementAssignmentIds: Set<String>): List<WageObligationResponse> =
        wages.filter { it.assignment !in placementAssignmentIds }

    /** The placements that matter to «طلباتي»: applied, offered, seated. */
    fun mine(placements: List<PlacementResponse>): List<PlacementResponse> =
        placements.filter { it.myApplication != null || it.mySeat != null }

    /** The seat's one-line state, in the worker's words. */
    fun seatMessage(seat: SeatResponse, pays: List<PeriodPayResponse>): String? {
        val late = pays.firstOrNull { it.isLate }
        return when (seat.status) {
            "OFFERED" -> "عُرض عليك مقعد: راجع الشروط واقبل العرض مرة واحدة، أو ارفضه."
            "ACCEPTED" -> "قُبل مقعدك. تبدأ أيام العمل في تاريخ البداية وتظهر هنا يومًا بيوم."
            "PAUSED_UNPAID" -> late?.lateMessage?.takeIf { it.isNotBlank() }
                ?: "توقف المقعد لتأخر أجر الفترة. تُستأنف الأيام حين تسجّل الجهة المستضيفة الدفع، والأيام الفائتة لا تُحتسب."
            "WITHDRAWN" -> "انسحبت من هذا المقعد" + (seat.endReason.takeIf { it.isNotBlank() }?.let { ". السبب: $it" } ?: ".")
            "TERMINATED" -> "أُنهي هذا المقعد" + (seat.endReason.takeIf { it.isNotBlank() }?.let { ". $it" } ?: ".")
            "COMPLETED" -> "اكتمل المقعد بانتهاء فرصة العمل الممتدة. أيامك المسجَّلة تبقى مستحقة حتى تُدفع."
            else -> null
        }
    }

    /** What the worker reads on a period card besides its status. */
    fun periodMessage(pp: PeriodPayResponse): String? = when {
        pp.isLate && pp.lateMessage.isNotBlank() -> pp.lateMessage
        pp.isLate -> "تأخر أجر هذه الفترة عن موعده. أُبلغت المؤسسة ووَثْب."
        pp.awaitsWorker -> pp.reportHint.takeIf { it.isNotBlank() }
            ?: "أعلنت الجهة المستضيفة دفع أجر الفترة. أكّد الاستلام مرة واحدة عن الفترة كلها، أو أبلغ إن كان ناقصًا أو لم يصل."
        pp.status == "DISPUTED" -> "أبلغت عن مشكلة في أجر هذه الفترة، ويحسمها مشرف وَثْب."
        pp.status == "VERIFIED" -> "أُكّد استلام أجر هذه الفترة. أيامها الآن موثّقة."
        pp.status == "OPEN" -> "الفترة جارية: يُجمع أجر أيامها المسجَّلة ويُدفع بعد نهايتها."
        pp.status == "DUE" -> "أُغلقت الفترة. موعد الدفع ${pp.effectiveDueDate}."
        else -> null
    }

    /** The extension request on a period, in the worker's or host's words. */
    fun extensionMessage(pp: PeriodPayResponse): String? {
        val e = pp.extensionRequest ?: return null
        val until = e.requestedUntil
        return when (e.status) {
            "PENDING" -> "طُلب تمديد موعد الدفع إلى $until، ويقرر فيه ${e.deciderDisplay.ifBlank { "المؤسسة" }}."
            "REROUTED" -> "حُوِّل طلب التمديد إلى المؤسسة ليقرر فيه مدير البرنامج. الموعد الحالي ${pp.effectiveDueDate}."
            "APPROVED" -> "قُبل تمديد موعد الدفع إلى $until" + (e.decidedAsDisplay.takeIf { it.isNotBlank() }?.let { " (قرره $it)" } ?: "") + "."
            "REFUSED" -> "رُفض طلب التمديد. يبقى موعد الدفع ${pp.effectiveDueDate}."
            else -> null
        }
    }

    const val UNTIL_REQUIRED = "حدّد التاريخ المطلوب للدفع."
    const val UNTIL_NOT_AFTER = "التاريخ المطلوب يجب أن يكون بعد موعد الدفع الحالي."
    fun tooLong(maxDays: Int) = "أقصى تمديد في الطلب الواحد ${maxDays} يومًا بعد موعد الدفع الحالي."

    /** The client-side check of an extension date, before the server's (the same rule). */
    fun extensionDateError(until: String?, effectiveDue: String, maxDays: Int): String? {
        val wanted = runCatching { LocalDate.parse((until ?: "").take(10)) }.getOrNull() ?: return UNTIL_REQUIRED
        val due = runCatching { LocalDate.parse(effectiveDue.take(10)) }.getOrNull() ?: return null
        if (!wanted.isAfter(due)) return UNTIL_NOT_AFTER
        if (wanted.isAfter(due.plusDays(maxDays.toLong()))) return tooLong(maxDays)
        return null
    }

    /** A placement form's checks before the server's. */
    fun placementFormError(title: String, startDate: String, endDate: String, weekdays: List<Int>, startTime: String,
                           endTime: String, wageIls: Long?, seats: Int?): String? = when {
        title.isBlank() -> "اكتب عنوان فرصة العمل الممتدة."
        startDate.isBlank() || endDate.isBlank() -> "اختر تاريخي البداية والنهاية."
        endDate < startDate -> "تاريخ النهاية يجب أن يكون في تاريخ البداية أو بعده."
        weekdays.isEmpty() -> "اختر يوم عمل واحدًا في الأسبوع على الأقل."
        startTime.isBlank() || endTime.isBlank() || endTime <= startTime -> "يجب أن يكون وقت الانتهاء بعد وقت البدء."
        wageIls == null || wageIls <= 0 -> "اكتب الأجر اليومي بالشيكل."
        seats == null || seats !in 1..200 -> "عدد المقاعد من ١ إلى ٢٠٠."
        else -> null
    }

    /** The per-day wage actions a generated day never offers: the period screen is the way. */
    fun showsDailyWageActions(assignment: AssignmentResponse?): Boolean = assignment?.isPlacementDay != true
}
