package com.yawmiyati.app.data.admin

import com.yawmiyati.app.data.api.CategoryBody
import com.yawmiyati.app.data.api.CategoryRow
import com.yawmiyati.app.ui.utils.digitsOnly
import com.yawmiyati.app.ui.utils.toArabic

/**
 * «القطاعات» (iOS CategoriesView.swift): the sectors of work opportunities. A stopped sector leaves every new choice and
 * old records keep showing it; only a sector nothing uses can be deleted. The words and rules, apart from the screen.
 */
object CategoryRules {
    const val NOTE = "القطاع الموقوف لا يظهر في أي اختيار جديد، ويبقى ظاهرًا في السجلات القديمة. لا يُحذف إلا قطاع لم يُستعمل."
    const val NEW_TITLE = "قطاع جديد"
    const val EDIT_TITLE = "تعديل القطاع"
    const val ADDED = "أُضيف القطاع"
    const val SAVED = "حُفظ القطاع"
    const val DELETED = "حُذف القطاع"

    fun status(c: CategoryRow) = if (c.active) "مفعّل" else "موقوف"

    fun orderLine(c: CategoryRow) = "الترتيب ${c.sortOrder.toArabic()} · ${c.code}"

    fun usageLine(c: CategoryRow) = if (c.usageDisplay.isEmpty()) "غير مستعمل بعد" else "مستعمل في: ${c.usageDisplay}"

    /** The stop / reactivate button (only when the sector can be stopped). */
    fun toggleLabel(c: CategoryRow) = if (c.active) "إيقاف" else "إعادة التفعيل"

    fun toggledMessage(active: Boolean) = if (active) "أُعيد تفعيل القطاع" else "أُوقف القطاع"

    fun deleteMessage(c: CategoryRow) = "«${c.nameAr}» لم يُستعمل في أي سجل، فيُحذف نهائيًا."

    /** The form's fields as it opens: empty for a new sector, the sector's for an edit (the order in ASCII digits, shown in Arabic ones). */
    fun initialFields(row: CategoryRow?): List<String> =
        if (row == null) listOf("", "", "", "")
        else listOf(row.nameAr, row.nameEn, row.keywords, row.sortOrder.toString())

    /** «حفظ» needs both names. */
    fun canSave(nameAr: String, nameEn: String) = nameAr.isNotBlank() && nameEn.isNotBlank()

    /** The form as sent: trimmed; an order with no digits is left out (a new sector goes last, an edit keeps its order). */
    fun body(nameAr: String, nameEn: String, keywords: String, order: String) = CategoryBody(
        nameAr = nameAr.trim(), nameEn = nameEn.trim(), keywords = keywords.trim(),
        sortOrder = order.digitsOnly().toIntOrNull(),
    )

    fun codeLine(row: CategoryRow) = "الرمز: ${row.code} (لا يتغيّر)"
}
