package com.yawmiyati.app.data.admin

import com.yawmiyati.app.data.api.ReconciliationItem
import com.yawmiyati.app.data.api.ReconciliationReport
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicNumerals
import java.time.LocalDate

/**
 * «المطابقة الأسبوعية» (iOS ReconciliationView.swift): per week, what does not match yet. «لم يصلني» on a daily payment
 * is settled from «الدفع اليومي» («تم الحل»). The words and rules, apart from the screen.
 */
object ReconciliationRules {
    const val ALL_MATCH = "كل شيء متطابق في هذا الأسبوع."
    const val FILE_NAME = "wathb-reconciliation.csv"

    /** The sections, in the order shown (a section with nothing is not shown). */
    val ORDER = listOf(
        "wages_unconfirmed", "wages_disputed", "duplicate_references", "fund_unconfirmed", "fund_not_received",
        "wathb_unconfirmed", "wathb_not_received", "institution_unconfirmed", "institution_not_received",
        "programme_returns_due",
    )

    fun title(key: String): String = when (key) {
        "wages_unconfirmed" -> "أجور أُعلن دفعها ولم يؤكدها العامل"
        "wages_disputed" -> "أجور عليها اعتراض"
        "duplicate_references" -> "رقم عملية مستعمل أكثر من مرة"
        "fund_unconfirmed" -> "دعم الصندوق: لم تؤكده المنشأة"
        "fund_not_received" -> "دعم الصندوق: «لم يصلني»"
        "institution_unconfirmed" -> "دعم المؤسسات: لم تؤكده المنشأة"
        "institution_not_received" -> "دعم المؤسسات: «لم يصلني»"
        "wathb_unconfirmed" -> "وَثْب يدفع عنكم: لم تؤكده المنشأة"
        "wathb_not_received" -> "وَثْب يدفع عنكم: «لم يصلني»"
        "programme_returns_due" -> "أرصدة برامج تنتظر الإعادة إلى المؤسسة"
        else -> key
    }

    fun thresholdsLine(r: ReconciliationReport) =
        "الأجر غير المؤكد بعد ${r.thresholds.wageHours.toArabic()} ساعة، والدعم غير المؤكد بعد ${r.thresholds.supportDays.toArabic()} أيام."

    /** The sections shown, in order, each with its items (none empty). */
    fun sections(r: ReconciliationReport): List<Pair<String, List<ReconciliationItem>>> =
        ORDER.mapNotNull { key -> r.sections[key]?.takeIf { it.isNotEmpty() }?.let { key to it } }

    fun heading(key: String, count: Int) = "${title(key)} (${count.toArabic()})"

    fun weekRange(r: ReconciliationReport) = "${formatArabicDate(r.weekStart)} – ${formatArabicDate(r.weekEnd)}"

    /** «التالي» stops at the current week. */
    fun canGoNext(week: LocalDate, today: LocalDate) = !week.plusDays(7).isAfter(today)

    fun amount(item: ReconciliationItem) = item.amountDisplay.orEmpty().toArabicNumerals()

    fun workerLine(item: ReconciliationItem): String? = item.workerName?.takeIf { it.isNotEmpty() }?.let { "العامل: $it" }

    fun referenceLine(item: ReconciliationItem): String? = item.reference.takeIf { it.isNotEmpty() }?.let { "الرقم: $it" }

    /** «١٠ ديسمبر · منذ ٣٠ ساعة · …». */
    fun line(item: ReconciliationItem): String {
        val parts = mutableListOf<String>()
        item.date?.let { parts += formatArabicDate(it) }
        item.waitingHours?.let { hours ->
            parts += if (hours >= 48) "منذ ${(hours / 24).toArabic()} أيام" else "منذ ${hours.toArabic()} ساعة"
        }
        if (item.detail.isNotEmpty() && item.section != "duplicate_references") parts += item.detail
        if (item.section == "programme_returns_due") parts += if (item.status == "overdue") "فات الموعد" else "قبل الموعد"
        if (item.section == "duplicate_references") parts += item.status.replace(" uses", " استعمالات")
        return parts.joinToString(" · ")
    }
}
