package com.yawmiyati.app.viewmodels

import com.yawmiyati.app.data.api.AssignmentResponse
import com.yawmiyati.app.data.api.PeriodPayResponse
import com.yawmiyati.app.data.api.PlacementApplicationResponse
import com.yawmiyati.app.data.api.PlacementResponse
import com.yawmiyati.app.data.api.SeatResponse
import com.yawmiyati.app.data.api.WageObligationResponse
import com.yawmiyati.app.data.placements.isPlacementDay
import com.yawmiyati.app.ui.utils.GAZA
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.formatArabicDayMonth
import com.yawmiyati.app.ui.utils.gazaDate
import com.yawmiyati.app.ui.utils.ltrIsolated
import java.time.DayOfWeek
import java.time.LocalDate

/** Who reads a period's card: the same status is told in each one's own words. */
enum class PeriodViewer { WORKER, HOST, ADMIN }

/** A row of the admin's lists: an ordinary day's item alone, or one row for a whole period's items. */
sealed class AdminRow<T> {
    data class Single<T>(val item: T) : AdminRow<T>()
    data class Period<T>(val pay: PeriodPayResponse, val items: List<T>) : AdminRow<T>()
}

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

    /**
     * What a period card says besides its status, in the viewer's own words: the worker is asked to confirm or
     * report, the host is told what to record and what the pause means, the admin reads who waits for whom. The
     * server's sentence (late_message, report_hint) comes first: it is already written for the viewer's role.
     */
    fun periodMessage(pp: PeriodPayResponse, viewer: PeriodViewer = PeriodViewer.WORKER): String? {
        val since = pp.lateSince?.takeIf { it.isNotBlank() }?.let { " منذ ${formatArabicDate(it)}" } ?: ""
        val reference = pp.transactionReference.takeIf { it.isNotBlank() }?.let { " برقم العملية ${it.ltrIsolated()}" } ?: ""
        val declared = pp.status == "AWAITING_ACK" || pp.status == "DECLARED"
        return when (viewer) {
            PeriodViewer.WORKER -> when {
                pp.isLate && pp.lateMessage.isNotBlank() -> pp.lateMessage
                pp.isLate -> "تأخر أجر هذه الفترة عن موعده$since. أُبلغت المؤسسة ووَثْب، وتوقفت أيام العمل حتى يُسجَّل الدفع."
                pp.awaitsWorker && pp.reportHint.isNotBlank() -> pp.reportHint
                declared -> "أعلنت الجهة المستضيفة دفع أجر الفترة. أكّد الاستلام مرة واحدة عن الفترة كلها، أو أبلغ إن كان ناقصًا أو لم يصل."
                pp.status == "DISPUTED" -> "أبلغت عن مشكلة في أجر هذه الفترة، ويحسمها مشرف وَثْب."
                pp.status == "VERIFIED" -> "أُكّد استلام أجر هذه الفترة. أيامها الآن موثّقة."
                pp.status == "OPEN" -> "الفترة جارية: يُجمع أجر أيامها المسجَّلة ويُدفع بعد نهايتها."
                pp.status == "DUE" -> "أُغلقت الفترة، وأجرها مستحق في موعده المذكور أعلاه."
                else -> null
            }
            PeriodViewer.HOST -> when {
                pp.isLate -> "تأخر أجر هذه الفترة عن موعده$since. المقعد متوقف: سجّل الدفع ليستأنف العامل عمله، والأيام الفائتة أثناء التوقف لا تُحتسب. أُبلغت المؤسسة ووَثْب."
                declared -> "سُجِّل الدفع$reference. بانتظار تأكيد العامل مرة واحدة عن الفترة كلها."
                pp.status == "DISPUTED" -> "أبلغ العامل أن الأجر ناقص أو لم يصل. يحسم مشرف وَثْب نزاع أيام الفترة."
                pp.status == "VERIFIED" -> "أكّد العامل استلام أجر الفترة. أيامها الآن موثّقة."
                pp.status == "OPEN" -> "الفترة جارية: يُجمع أجر أيامها المسجَّلة، وتُغلق بعد نهايتها."
                pp.status == "DUE" -> "أُغلقت الفترة. حوّل المبلغ كاملًا إلى محفظة العامل وسجّل رقم العملية قبل الموعد المذكور أعلاه."
                else -> null
            }
            PeriodViewer.ADMIN -> when {
                pp.isLate -> "تأخر أجر هذه الفترة عن موعده$since. المقعد متوقف حتى تسجّل الجهة المستضيفة الدفع، وأُبلغت المؤسسة."
                declared -> "سجّلت الجهة المستضيفة الدفع$reference، وبانتظار تأكيد العامل مرة واحدة عن الفترة كلها."
                pp.status == "DISPUTED" -> "أبلغ العامل عن مشكلة في أجر الفترة. يُحسم النزاع عن أيام الفترة كلها من «نزاعات الأجور»."
                pp.status == "VERIFIED" -> "أكّد العامل استلام أجر الفترة. أيامها موثّقة."
                pp.status == "OPEN" -> "الفترة جارية لدى الجهة المستضيفة، وتُغلق بعد نهايتها."
                pp.status == "DUE" -> "أُغلقت الفترة، وأجرها مستحق لدى الجهة المستضيفة في الموعد المذكور أعلاه."
                else -> null
            }
        }
    }

    // ── a generated day, on the worker's day screen ──────────────────────────

    /** The words of a placement day; the daily screen keeps its own words, never changed there. */
    object DayWords {
        const val TITLE = "يوم العمل"
        const val STATUS = "حالة اليوم"
        const val FINISH = "إتمام اليوم"
        const val HOST = "الجهة المستضيفة"
        const val BY_HOST = "(سجّلته الجهة المستضيفة)"
        const val REQUEST = "سيصل طلب تأكيد يومك إلى الجهة المستضيفة. إن لم ترد خلال ٢٤ ساعة يُسجَّل اليوم تلقائيًا، ويُدفع أجره مع الفترة."
        const val SENT = "✓ أرسلت طلب تأكيد يومك. بانتظار الجهة المستضيفة، ويُسجَّل تلقائيًا بعد ٢٤ ساعة إن لم ترد."
        const val SENT_TOAST = "أُرسل طلب تأكيد اليوم"
        const val HOST_RECORDED = "سجّلت الجهة المستضيفة إتمام اليوم. هل هذا صحيح؟"
        const val RECORDED = "✓ سُجِّل اليوم."
        const val DISPUTED = "اعتُرض على إتمام اليوم، والنزاع لدى مشرف وَثْب."
        const val HOST_CARD = "أتمّ العامل يوم العمل ويطلب تأكيده. إن لم ترد خلال ٢٤ ساعة يُسجَّل اليوم تلقائيًا."
        const val UPCOMING = "قادم"
        /** Where the daily screen offers «إلغاء المهمة»: a placement day is never cancelled one by one (the server refuses). */
        const val NO_CANCEL_WORKER = "لا يُلغى يوم من فرصة عمل ممتدة. إن تعذّر حضورك فأضف عذرًا من صفحة المقعد، وللخروج من الفرصة استخدم «الانسحاب من المقعد»."
        const val NO_CANCEL_HOST = "لا يُلغى يوم من فرصة عمل ممتدة. إن لم يحضر العامل يُسجَّل غيابه تلقائيًا، ولإنهاء المقعد استخدم «طلب إنهاء المقعد»."

        /** Before the work date: «يبدأ ١ يناير ٢٠٢٧ الساعة ٨:٠٠ صباحًا», no dash. */
        fun upcomingLine(date: String, time: String): String = "يبدأ $date الساعة $time"

        // the host's «المهام» card of a placement day (section 9: never recorded by the host alone)
        const val HOST_CONFIRM = "تأكيد إتمام اليوم"
        const val HOST_RECORD_DIALOG = "يُرسل تسجيلك إلى العامل ليؤكده، ويُسجَّل اليوم عند تأكيده. لا يُسجَّل اليوم من دون العامل."
        const val HOST_RECORD_TOAST = "أُرسل التسجيل إلى العامل ليؤكده"
        const val HOST_WAITING = "سجّلت إتمام اليوم، وهو بانتظار تأكيد العامل."
        const val HOST_RECORDED_DONE = "سُجِّل اليوم، ويُدفع أجره مع الفترة."
        const val HOST_ABSENT = "سُجِّل هذا اليوم غيابًا، ولا يُسجَّل إتمامه. للعامل أن يضيف عذرًا من صفحة مقعده."
        const val HOST_EXCUSED = "أضاف العامل عذرًا عن غيابه، ولا يُسجَّل اليوم."
        const val WORKER_ABSENT = "سُجِّل هذا اليوم غيابًا، فلا يُسجَّل حضوره ولا إتمامه. إن كان لك عذر فأضفه من صفحة المقعد."
    }

    /** What the host's card of a placement day offers, from the seat calendar's state (the server's `placements.state`). */
    enum class HostDayAction { NONE, RECORD, CONFIRM, WAITING_WORKER, RECORDED, ABSENT, EXCUSED, DISPUTED }

    /**
     * «قادم» or «حضر» on the work day itself: the host may record the day, a request the worker confirms (RECORD).
     * «أتمّ» by the worker: confirm or «لم يتم العمل» (CONFIRM); «أتمّ» by the host: waiting for the worker. «مسجَّل»
     * and «موثّق»: nothing to press. «غائب» and «غائب بعذر»: nothing to press, the sentence that points to the excuse.
     * Before the work date: nothing (the server refuses too).
     */
    fun hostDayAction(state: String?, completionStatus: String?, requestedByWorker: Boolean?, isWorkDay: Boolean,
                      assignmentStatus: String): HostDayAction {
        if (assignmentStatus !in listOf("ACCEPTED", "ACTIVE", "COMPLETED")) return HostDayAction.NONE
        if (completionStatus == "DISPUTED") return HostDayAction.DISPUTED
        return when (state) {
            "ABSENT" -> HostDayAction.ABSENT
            "EXCUSED" -> HostDayAction.EXCUSED
            "RECORDED", "VERIFIED" -> HostDayAction.RECORDED
            "DONE" -> if (requestedByWorker == true) HostDayAction.CONFIRM else HostDayAction.WAITING_WORKER
            "ATTENDED", "UPCOMING" -> if (isWorkDay) HostDayAction.RECORD else HostDayAction.NONE
            else -> HostDayAction.NONE
        }
    }

    /** The worker's day screen: an absent or excused day offers no check-in and no finish. */
    fun dayClosed(state: String?): Boolean = state == "ABSENT" || state == "EXCUSED"

    /**
     * The day screen's heading on a placement day, the same state the seat's calendar shows for the same day: «قادم»
     * until the worker checks in, «حضر» after, «أتمّ» once the day is marked done, «مسجَّل» once the host confirmed it.
     * It changes nothing about when check-in is allowed.
     */
    fun dayHeading(attended: Boolean, completionStatus: String?): String = when {
        completionStatus == "CONFIRMED" -> "مسجَّل"
        completionStatus == "SUBMITTED" -> "أتمّ"
        attended -> "حضر"
        else -> "قادم"
    }

    /** «قررته المؤسسة» or «قرره مشرف وَثْب»: who decided an extension, with the right agreement. */
    fun decidedBy(decidedAs: String?, display: String): String = when (decidedAs) {
        "INSTITUTION" -> "قررته المؤسسة"
        "WATHB" -> "قرره مشرف وَثْب"
        else -> display.takeIf { it.isNotBlank() }?.let { "بقرار من $it" } ?: ""
    }

    /** The extension request on a period, in the worker's or host's words. */
    fun extensionMessage(pp: PeriodPayResponse): String? {
        val e = pp.extensionRequest ?: return null
        val until = formatArabicDate(e.requestedUntil)
        val due = formatArabicDate(pp.effectiveDueDate)
        return when (e.status) {
            "PENDING" -> "طُلب تمديد موعد الدفع إلى $until، ويقرر فيه ${e.deciderDisplay.ifBlank { "المؤسسة" }}."
            "REROUTED" -> "حُوِّل طلب التمديد إلى المؤسسة ليقرر فيه مدير البرنامج. الموعد الحالي $due."
            "APPROVED" -> "قُبل تمديد موعد الدفع إلى $until" + (decidedBy(e.decidedAs, e.decidedAsDisplay).takeIf { it.isNotBlank() }?.let { " ($it)" } ?: "") + "."
            "REFUSED" -> "رُفض طلب التمديد. يبقى موعد الدفع $due."
            else -> null
        }
    }

    /** «برنامج التشغيل الممتد»: the programme's name after the word, never the word twice. */
    fun programmeLine(name: String): String = name.trim().let { if (it.startsWith("برنامج")) it else "برنامج $it" }

    /**
     * «المتقدّمون» on the host's screen: the applications not yet decided and the refused or withdrawn ones. An
     * application whose worker was offered a seat lives under «المقاعد» with the seat's real state (offered, accepted,
     * active, paused, withdrawn …), never here as «معروضة».
     */
    fun applicantsShown(applications: List<PlacementApplicationResponse>): List<PlacementApplicationResponse> =
        applications.filter { it.status != "OFFERED" }

    fun applicantsUnderSeats(applications: List<PlacementApplicationResponse>): Int = applications.count { it.status == "OFFERED" }

    // ── the seat's frozen terms ─────────────────────────────────────────────

    fun seatTerm(seat: SeatResponse, key: String): String = seat.termsSnapshot?.get(key)?.toString().orEmpty()

    fun seatWeekdays(seat: SeatResponse): List<Int> =
        (seat.termsSnapshot?.get("working_weekdays") as? List<*>)?.mapNotNull { (it as? Number)?.toInt() }.orEmpty()

    fun seatGraceDays(seat: SeatResponse): Int? = (seat.termsSnapshot?.get("pay_grace_days") as? Number)?.toInt()

    /** The first working day on or after today (Python weekdays: 0 Monday … 6 Sunday), within the end date. */
    fun firstWorkingDay(startDate: String, endDate: String, weekdays: List<Int>, today: LocalDate): LocalDate? {
        val start = runCatching { LocalDate.parse(gazaDate(startDate)) }.getOrNull() ?: return null
        val end = runCatching { LocalDate.parse(gazaDate(endDate)) }.getOrNull() ?: LocalDate.MAX
        if (weekdays.isEmpty()) return null
        var day = if (today.isAfter(start)) today else start
        repeat(7) {
            if (day.isAfter(end)) return null
            if (day.dayOfWeek.value - 1 in weekdays) return day
            day = day.plusDays(1)
        }
        return null
    }

    fun dayName(day: LocalDate): String = WEEKDAYS.first { it.first == day.dayOfWeek.value - 1 }.second

    /** The empty «أيام العمل» of a seat with no day yet: «أول يوم عمل: الأحد ٣ يناير. تظهر أيامك هنا يومًا بيوم.» */
    fun firstDayLine(seat: SeatResponse, today: LocalDate = LocalDate.now(GAZA)): String {
        val first = firstWorkingDay(seatTerm(seat, "start_date"), seatTerm(seat, "end_date"), seatWeekdays(seat), today)
            ?: return "تظهر أيامك هنا يومًا بيوم من تاريخ البداية."
        return "أول يوم عمل: ${dayName(first)} ${formatArabicDayMonth(first.toString())}. تظهر أيامك هنا يومًا بيوم."
    }

    // ── the consent dialog ──────────────────────────────────────────────────

    /**
     * One title and flowing paragraphs: the server's consent text opens with its own title line (dropped when the
     * dialog shows it) and wraps sentences with hard line breaks (joined; a blank line still separates paragraphs).
     */
    fun consentParts(title: String, text: String): Pair<String, String> {
        val lines = text.trim().lines()
        val body = if (lines.firstOrNull()?.trim() == title.trim() || lines.firstOrNull()?.trim()?.let { title.endsWith(it) } == true) lines.drop(1) else lines
        val paragraphs = body.joinToString("\n").trim().split(Regex("\n[ \t]*\n")).map { it.lines().joinToString(" ") { l -> l.trim() }.trim() }
        return title to paragraphs.filter { it.isNotEmpty() }.joinToString("\n\n")
    }

    // ── the admin's lists ───────────────────────────────────────────────────

    /**
     * One row per period: the items (disputes, wages) whose wage belongs to a period pay are folded into one row for
     * that period, in the place of their first item; an ordinary day's item stays a row of its own.
     */
    fun <T> groupByPeriod(items: List<T>, wageIdOf: (T) -> String?, payOf: (String?) -> PeriodPayResponse?): List<AdminRow<T>> {
        val rows = mutableListOf<AdminRow<T>>()
        val byPeriod = linkedMapOf<Int, MutableList<T>>()
        val index = mutableMapOf<Int, Int>()
        for (item in items) {
            val pay = payOf(wageIdOf(item))
            if (pay == null) { rows += AdminRow.Single(item); continue }
            val list = byPeriod.getOrPut(pay.id) { index[pay.id] = rows.size; rows += AdminRow.Period(pay, mutableListOf()); mutableListOf() }
            list += item
            rows[index.getValue(pay.id)] = AdminRow.Period(pay, list.toList())
        }
        return rows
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
