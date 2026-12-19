package com.yawmiyati.app.data.admin

import com.yawmiyati.app.data.api.SupportPaymentIssue
import com.yawmiyati.app.data.programmes.ReserveFormat
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicAmountDisplay
import java.time.OffsetDateTime

/**
 * «مشاكل دفعات الدعم» (iOS SupportPaymentIssuesView.swift): the support payments a business said it did not receive.
 * The admin talks to both sides, then closes the report with a note; the payment record itself does not change.
 */
object SupportPaymentIssueRules {
    const val EMPTY = "لا توجد بلاغات «لم أستلمها» عن دفعات الدعم."
    const val OPEN_HEADER = "بلاغات مفتوحة"
    const val RESOLVED_HEADER = "بلاغات أُغلقت"
    const val CONFIRM_TITLE = "إغلاق البلاغ"
    const val CONFIRM_MESSAGE = "اكتب ما انتهى إليه تواصلك مع المنشأة والمؤسسة. هذا يُغلق البلاغ فقط، ولا يغيّر سجل الدفعة " +
        "نفسها: مبلغها ورقم مرجعها يبقيان كما سجّلتهما المؤسسة."
    const val RESOLVED_TOAST = "أُغلق البلاغ، وبقي سجل الدفعة كما هو"

    /** Open reports first (as the server sends them), then the closed ones, the latest closed first. */
    fun grouped(rows: List<SupportPaymentIssue>): Pair<List<SupportPaymentIssue>, List<SupportPaymentIssue>> =
        rows.filter { it.isOpen } to rows.filterNot { it.isOpen }.sortedByDescending { instant(it.resolvedAt) }

    /** The rows after [id]'s report was closed (it moves to «بلاغات أُغلقت»). */
    fun resolving(rows: List<SupportPaymentIssue>, id: String, at: String, notes: String): List<SupportPaymentIssue> =
        rows.map { if (it.id == id) it.copy(resolvedAt = at, resolutionNotes = notes.trim()) else it }

    fun badge(i: SupportPaymentIssue) = if (i.isOpen) "مفتوح" else "أُغلق"

    fun programmeLine(i: SupportPaymentIssue): String =
        if (i.programme.isNullOrBlank()) i.institution else "${i.programme} · ${i.institution}"

    fun amount(i: SupportPaymentIssue) = i.amountDisplay.toArabicAmountDisplay()

    fun weekLine(i: SupportPaymentIssue) =
        "الأسبوع ${i.weekNumber.toArabic()} · ${formatArabicDate(i.weekStart)} – ${formatArabicDate(i.weekEnd)}"

    fun referenceLine(i: SupportPaymentIssue): String? = i.reference?.takeIf { it.isNotBlank() }?.let { "رقم المرجع: $it" }

    fun reportedLine(i: SupportPaymentIssue) = "أبلغت المنشأة: ${ReserveFormat.moment(i.respondedAt ?: i.recordedAt)}"

    fun closedLine(i: SupportPaymentIssue) = "أُغلق: ${ReserveFormat.moment(i.resolvedAt)}"

    fun notesLine(i: SupportPaymentIssue): String? =
        i.resolutionNotes.takeIf { it.isNotBlank() }?.let { "ملاحظة الإغلاق: $it" }

    fun confirmSubtitle(i: SupportPaymentIssue) = "${i.business} — ${amount(i)}"

    private fun instant(iso: String?) = iso?.let { runCatching { OffsetDateTime.parse(it).toInstant() }.getOrNull() }
        ?: java.time.Instant.MIN
}
