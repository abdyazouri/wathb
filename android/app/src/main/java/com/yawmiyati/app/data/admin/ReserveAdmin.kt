package com.yawmiyati.app.data.admin

import com.yawmiyati.app.data.api.AccountBalance
import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.AdminReserveApi
import com.yawmiyati.app.data.api.CountRequest
import com.yawmiyati.app.data.api.DecisionRequest
import com.yawmiyati.app.data.api.MoneyAccountRequest
import com.yawmiyati.app.data.api.MoneyAccountRow
import com.yawmiyati.app.data.api.NamedRef
import com.yawmiyati.app.data.api.NoteRequest
import com.yawmiyati.app.data.api.OperatingRequest
import com.yawmiyati.app.data.api.PayoutTransfer
import com.yawmiyati.app.data.api.ReasonRequest
import com.yawmiyati.app.data.api.ReconciliationDue
import com.yawmiyati.app.data.api.ReferenceFeeRequest
import com.yawmiyati.app.data.api.RefundSentRequest
import com.yawmiyati.app.data.api.ReserveCount
import com.yawmiyati.app.data.api.ReservePayout
import com.yawmiyati.app.data.api.ReserveReconciliation
import com.yawmiyati.app.data.api.ReserveRules
import com.yawmiyati.app.data.api.ReserveSeatResponse
import com.yawmiyati.app.data.api.ReserveTopUpRequest
import com.yawmiyati.app.data.api.ReserveWeekRow
import com.yawmiyati.app.data.api.ServerAction
import com.yawmiyati.app.data.programmes.ReserveFormat
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicNumerals
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** «الرصيد المحجوز» for the admin: every request of iOS API+Reserve.swift (admin part). */
class AdminReserveRepository(private val api: AdminReserveApi = ApiClient.adminReserveApi) {
    suspend fun rules() = adminCall { api.rules() }
    suspend fun topUps() = adminCall { api.topUps() }
    suspend fun recordTopUp(r: ReserveTopUpRequest) = adminCall { api.recordTopUp(r) }
    suspend fun voidTopUp(id: Int, reason: String) = adminCall { api.voidTopUp(id, ReasonRequest(reason)) }
    suspend fun rejectClaim(id: Int, note: String) = adminCall { api.rejectClaim(id, NoteRequest(note)) }
    suspend fun payouts(status: String?) = adminCall { api.payouts(status) }
    suspend fun payoutSent(id: Int, reference: String, fee: Long, via: String? = null) =
        adminCall { api.payoutSent(id, ReferenceFeeRequest(reference, fee, via)) }
    suspend fun payoutFailed(id: Int, reason: String) = adminCall { api.payoutFailed(id, ReasonRequest(reason)) }
    suspend fun payoutDecide(id: Int, decision: String, note: String) =
        adminCall { api.payoutDecide(id, DecisionRequest(decision, note)) }
    suspend fun payoutAction(id: Int, key: String) = adminCall { api.payoutAction(id, key) }
    suspend fun payoutBatchAction(key: String) = adminCall { api.payoutBatchAction(key) }
    suspend fun refunds() = adminCall { api.refunds() }
    suspend fun refundSent(id: Int, reference: String, fee: Long, destination: String?) =
        adminCall { api.refundSent(id, RefundSentRequest(reference, fee, destination)) }
    suspend fun refundCancel(id: Int, reason: String) = adminCall { api.refundCancel(id, ReasonRequest(reason)) }
    suspend fun weeks() = adminCall { api.weeks() }
    suspend fun reconciliation() = adminCall { api.reconciliation() }
    suspend fun recordCount(balances: List<AccountBalance>, note: String) =
        adminCall { api.recordCount(CountRequest(balances, note)) }
    suspend fun addMoneyAccount(name: String, kind: String, last4: String) =
        adminCall { api.addMoneyAccount(MoneyAccountRequest(name, kind, last4)) }
    suspend fun recordOperating(kind: String, amount: Long, reference: String, note: String) =
        adminCall { api.recordOperating(OperatingRequest(kind, amount, reference, note)) }
}

/**
 * The admin's rule sentences (fees, deadlines) and batch payout buttons, from the server; loaded by «الرصيد المحجوز»
 * and kept for its screens (iOS ReserveAdminTexts).
 */
object ReserveAdminTexts {
    private val _rules = MutableStateFlow<ReserveRules?>(null)
    val rules: StateFlow<ReserveRules?> = _rules

    suspend fun load(repository: AdminReserveRepository = AdminReserveRepository()) {
        (repository.rules() as? AdminResult.Success)?.let { _rules.value = it.data }
    }

    fun text(key: String): String = _rules.value?.texts?.get(key).orEmpty()
    val batchActions: List<ServerAction> get() = _rules.value?.payoutBatchActions.orEmpty()
}

/** The screens of «الرصيد المحجوز» (iOS ReserveHubView), in its order. */
enum class ReserveSection(val title: String, val subtitle: String) {
    PAYOUTS("الأجور المستحقة", "حوّل الأجر كاملًا للعامل، وسجّل رقم التحويل"),
    TOPUPS("تحويلات المنشآت", "سجّل الوارد إلى المحفظة التجارية، وطابق «أعلمنا بتحويلك»"),
    REFUNDS("الإعادات", "إعادة الأرصدة للمنشآت إلى آخر محفظة حوّلت منها"),
    WEEKS("الأسابيع والمقاعد", "حصص المنشآت، والبدائل، ودعم كل أسبوع"),
    COUNT("مطابقة الحسابات", "رصيد كل حساب يحفظ مال وَثْب مقابل ما في التطبيق"),
}

/** The button a payout's card offers by its state (besides the server's provider buttons). */
enum class PayoutButton(val label: String) {
    RECORD_SENT("حوّلت: سجّل الرقم"),
    NOT_ARRIVED("التحويل لم يصل"),
    DECIDE("قرّر"),
}

/** One business on «الأجور المستحقة» and its workers' payouts. */
data class PayoutGroup(val business: NamedRef, val rows: List<ReservePayout>)

/** The rules and words of the admin's «الرصيد المحجوز» (iOS ReserveAdminViews.swift), kept apart from the screens. */
object ReserveAdmin {
    const val FEE_FORMAT_ERROR = "الرسوم بالشيكل، مثل ٢٫٥"
    const val OPERATING_AMOUNT_ERROR = "اكتب مبلغ التمويل."
    const val NOTES_HINT = "لا تكتب اسمًا أو رقم هاتف في الملاحظة"

    /** The providers a business transfers from (the top-up form's «جهتها»). */
    val PROVIDERS = listOf("JAWWAL_PAY" to "جوال باي", "PALPAY" to "بال باي", "BANK_OF_PALESTINE" to "بنك فلسطين")

    /** The kinds of a new account holding Wathb money. */
    val ACCOUNT_KINDS = listOf("MERCHANT_WALLET" to "محفظة تجارية", "BANK" to "بنك", "OTHER" to "آخر")

    /** «ما يحفظه وَثْب حسب التطبيق»: the parts, in order. */
    val HOLDING_PARTS = listOf(
        "fund" to "صندوق وَثْب", "fund_fees" to "رسوم الصندوق", "wathb_programmes" to "برامج «وَثْب يدفع عنكم»",
        "reserved_balances" to "الأرصدة المحجوزة للمنشآت", "operating" to "مال وَثْب التشغيلي",
    )

    fun paymentMethod(provider: String): String = PROVIDERS.firstOrNull { it.first == provider }?.second ?: provider

    /** "40", "٤٠", "12.5", "١٢٫٥٠", "1,000" → agorot; null when it is not an amount (or has more than 2 decimals). */
    fun agorot(text: String): Long? {
        val s = StringBuilder()
        for (c in text.trim()) {
            when {
                Character.isDigit(c) -> s.append(Character.getNumericValue(c))
                c == '.' || c == '٫' -> s.append('.')
                c == ',' || c == '٬' || c == ' ' -> continue
                else -> return null
            }
        }
        if (s.isEmpty() || s.count { it == '.' } > 1) return null
        val parts = s.split(".")
        val whole = (parts[0].ifEmpty { "0" }).toLongOrNull() ?: return null
        var minor = 0L
        if (parts.size == 2) {
            val frac = parts[1]
            if (frac.length > 2) return null
            minor = if (frac.isEmpty()) 0 else frac.padEnd(2, '0').toLong()
        }
        if (whole > Long.MAX_VALUE / 100 - 1) return null
        return whole * 100 + minor
    }

    /** A fee as typed: blank is no fee; otherwise agorot, or null when it is not an amount. */
    fun fee(text: String): Long? = if (text.isBlank()) 0 else agorot(text)

    /** A wallet number as typed (any digits), ASCII digits only, keeping a leading "+". */
    fun wallet(text: String): String {
        val t = text.trim()
        val digits = t.filter { Character.isDigit(it) }.map { Character.getNumericValue(it) }.joinToString("")
        return (if (t.startsWith("+")) "+" else "") + digits
    }

    // ── payouts ──

    /** Why a payout waits, in a line (SHORT and HELD). */
    fun waitingLine(p: ReservePayout): String? = when (p.status) {
        "SHORT" -> if (p.shortReason == "support") "لا يكفيه دعم البرنامج لهذا الأسبوع بعد." else "لا يكفيه رصيد المنشأة المحجوز بعد."
        "HELD" -> if (p.disputeOpen == true) "على هذا اليوم اعتراض مفتوح: لا تحويل حتى يُحسم." else "حُسم الاعتراض: قرّر الدفع أو التحرير."
        else -> null
    }

    /** The card's own button: record a transfer, report it did not arrive, or decide after a dispute. */
    fun button(p: ReservePayout): PayoutButton? = when (p.status) {
        "QUEUED" -> PayoutButton.RECORD_SENT
        "SENT" -> if (p.wageStatus != "VERIFIED_PAID") PayoutButton.NOT_ARRIVED else null
        "HELD" -> if (p.disputeOpen != true) PayoutButton.DECIDE else null
        else -> null
    }

    /** The provider buttons the server offered on one payout (the dial action is drawn apart: [dialAction]). */
    fun providerActions(p: ReservePayout): List<ServerAction> = p.actions.orEmpty().filter { it.code == null }

    /** Jawwal Pay's transfer code for this payout, when the server offers it (its url is null on the demo). */
    fun dialAction(p: ReservePayout): ServerAction? =
        if (p.status == "QUEUED") p.actions.orEmpty().firstOrNull { it.code != null } else null

    /** «الأجور المستحقة» by business, in the server's order (the oldest due first), each with its workers' days. */
    fun groups(rows: List<ReservePayout>): List<PayoutGroup> =
        rows.groupBy { it.business.id }.values.map { PayoutGroup(it.first().business, it) }

    /** The payouts of a business to go through one after another: those the server offers a code for. */
    fun dialQueue(group: PayoutGroup): List<Int> = group.rows.filter { dialAction(it) != null }.map { it.id }

    /** From [from] on, the first payout in [queue] still waiting for its transfer; queue.size when none is left. */
    fun nextInQueue(queue: List<Int>, from: Int, rows: List<ReservePayout>): Int =
        (from until queue.size).firstOrNull { i -> rows.firstOrNull { it.id == queue[i] }?.let(::dialAction) != null }
            ?: queue.size

    fun workersLine(group: PayoutGroup) = "أيام العمل: ${group.rows.size.toArabic()}"

    fun queueButton(count: Int) = "حوّل لعمّالها واحدًا بعد الآخر (${count.toArabic()})"
    fun queueProgress(position: Int, count: Int) = "العامل ${(position + 1).toArabic()} من ${count.toArabic()}"
    const val QUEUE_DONE = "انتهت أجور هذه المنشأة. ما لم تسجّله يبقى في القائمة."
    const val USSD_REFERENCE_LABEL = "رقم التحويل من رسالة Jawwal Pay (اختياري)"
    const val USSD_MARK_NOTE = "لا يعرف التطبيق نتيجة الاتصال: سجّل التحويل إن نجح. يبقى تأكيد العامل هو الإثبات."
    const val USSD_VIA = "jawwal_ussd"

    /** The batch buttons on top of «للتحويل» (none on «حُوِّلت»). */
    fun batchActions(sentTab: Boolean, rules: ReserveRules?): List<ServerAction> =
        if (sentTab) emptyList() else rules?.payoutBatchActions.orEmpty()

    fun emptyPayouts(sentTab: Boolean) = if (sentTab) "لا أجور محوَّلة بعد." else "لا أجور بانتظار التحويل."

    /** «يُحوَّل قبل …» or «فات موعده: …» for a queued payout. */
    fun dueLine(p: ReservePayout): String? =
        if (p.status != "QUEUED") null else (if (p.overdue) "فات موعده: " else "يُحوَّل قبل ") + ReserveFormat.moment(p.dueAt)

    fun sharesLine(p: ReservePayout) =
        "من رصيد المنشأة ${p.businessShare.display.toArabicNumerals()} · من الدعم ${p.supportShare.display.toArabicNumerals()}"

    fun transferLine(t: PayoutTransfer) =
        "${if (t.failed) "✗" else "✓"} ${t.reference} · ${ReserveFormat.moment(t.sentAt)}${if (t.failed) " · ${t.failedReason}" else ""}"

    fun decisionToast(choice: String) = if (choice == "pay") "عاد إلى قائمة التحويل" else "حُرّر المبلغ"

    // ── top-ups ──

    /** The business–programme pairs the top-up form offers, from the weeks' seats (each once). */
    fun topUpPairs(weeks: List<ReserveWeekRow>): List<Pair<NamedRef, NamedRef>> {
        val seen = HashSet<String>()
        return weeks.flatMap { w -> w.seats.mapNotNull { s -> s.business?.let { it to w.programme } } }
            .filter { seen.add("${it.first.id}-${it.second.id}") }
    }

    // ── refunds ──

    fun refundReason(reason: String) = if (reason == "leaving") "غادرت البرنامج" else "بطلبها"

    // ── weeks ──

    fun seatLine(s: ReserveSeatResponse): String =
        "• ${s.business?.name.orEmpty()} — ${s.statusDisplay} · الحصة ${s.share.display.toArabicNumerals()}" +
            (if (ReserveFormat.stillToPay(s) > 0) " · باقٍ ${s.requested.display.toArabicNumerals()}" else "") +
            (if (s.replacement) " · بديلة" else "")

    fun weekDaysLine(w: ReserveWeekRow) =
        "${formatArabicDate(w.firstDay)} – ${formatArabicDate(w.lastDay)} · ${w.workDays.toArabic()} أيام عمل"

    // ── reconciliation ──

    /** The parts shown: «رسوم الصندوق» only when not zero. */
    fun visibleParts(r: ReserveReconciliation): List<Pair<String, String>> =
        HOLDING_PARTS.mapNotNull { (key, label) ->
            val m = r.holding(key) ?: return@mapNotNull null
            if (m.amount == 0L && key == "fund_fees") null else label to m.display.toArabicNumerals()
        }

    /** What is due or late, as notes (text, is it an error). */
    fun dueNotes(due: ReconciliationDue, reconcileNote: String): List<Pair<String, Boolean>> {
        val notes = mutableListOf<Pair<String, Boolean>>()
        val late = due.reconcileWeeks.filter { it.overdue }
        if (late.isNotEmpty()) {
            notes += "فات موعد المطابقة بعد إغلاق ${late.size.toArabic()} أسبوع. احفظ عدًّا جديدًا." to true
        } else if (due.reconcileWeeks.isNotEmpty()) {
            notes += "أُغلق ${due.reconcileWeeks.size.toArabic()} أسبوع منذ آخر عدّ. $reconcileNote" to false
        }
        if (due.payoutsOverdue > 0) notes += "${due.payoutsOverdue.toArabic()} أجر فات موعد تحويله." to true
        if (due.payoutsShort > 0) notes += "${due.payoutsShort.toArabic()} أجر لا يكفيه الرصيد." to false
        if (due.refundsOverdue > 0) notes += "${due.refundsOverdue.toArabic()} إعادة فات موعدها." to true
        return notes
    }

    fun accountLabel(a: MoneyAccountRow) = if (a.last4.isEmpty()) a.name else "${a.name} (…${a.last4})"

    /** Every active account needs its balance before the count can be saved. */
    fun countBalances(accounts: List<MoneyAccountRow>, typed: Map<Int, String>): List<AccountBalance>? =
        accounts.map { a -> AccountBalance(a.id, agorot(typed[a.id].orEmpty()) ?: return null) }

    fun countToast(c: ReserveCount) =
        if (c.matches) "حُفظ العدّ: متطابق" else "حُفظ العدّ: فرق ${c.difference.display.toArabicNumerals()}"

    fun countBadge(c: ReserveCount) = if (c.matches) "متطابق" else "فرق ${c.difference.display.toArabicNumerals()}"
}
