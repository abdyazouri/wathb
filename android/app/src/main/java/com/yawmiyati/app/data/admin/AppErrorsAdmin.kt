package com.yawmiyati.app.data.admin

import com.yawmiyati.app.data.api.AppErrorRow
import com.yawmiyati.app.data.programmes.ReserveFormat
import com.yawmiyati.app.ui.utils.toArabic

/**
 * «أخطاء قراءة الردود» (iOS AppErrorsView.swift): what the apps could not read, as they reported it. Searched by the
 * code a user sends («رمز الخطأ: I-3F9A2C»); kept 30 days, no personal data.
 */
object AppErrorRules {
    const val SEARCH_LABEL = "رمز الخطأ"

    /** The empty list's sentence: nothing at all, or nothing for the code typed. */
    fun emptyMessage(query: String) = if (query.isBlank()) "لا أخطاء مسجّلة في آخر ٣٠ يومًا." else "لا خطأ بهذا الرمز."

    fun platform(e: AppErrorRow) = if (e.platform == "ios") "آيفون" else "أندرويد"

    fun versionLine(e: AppErrorRow) = "${e.endpoint} · نسخة ${e.appVersion}"

    fun countLine(e: AppErrorRow) = "${e.count.toArabic()} مرة · آخرها ${ReserveFormat.moment(e.lastSeen)}"
}
