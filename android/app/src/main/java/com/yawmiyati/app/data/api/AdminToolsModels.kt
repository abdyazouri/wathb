package com.yawmiyati.app.data.api

import com.google.gson.annotations.SerializedName

/*
 * The JSON of the admin's tools (AdminToolsApi), same shapes as the iOS views that read them. What iOS reads as
 * optional is nullable here; everything else must be sent (TolerantJson).
 */

// ── «القطاعات» (backend jobs/admin_categories.py category_json; iOS CategoryRow) ──

data class CategoryRow(
    val id: Int,
    val code: String,
    @SerializedName("name_ar") val nameAr: String,
    @SerializedName("name_en") val nameEn: String,
    val keywords: String,
    @SerializedName("sort_order") val sortOrder: Int,
    val active: Boolean,
    @SerializedName("usage_display") val usageDisplay: String,
    @SerializedName("can_delete") val canDelete: Boolean,
    @SerializedName("can_stop") val canStop: Boolean,
)

/** Only the keys that are not null are sent (iOS CategoryBody). */
data class CategoryBody(
    @SerializedName("name_ar") val nameAr: String? = null,
    @SerializedName("name_en") val nameEn: String? = null,
    val keywords: String? = null,
    @SerializedName("sort_order") val sortOrder: Int? = null,
    val active: Boolean? = null,
)

// ── «أخطاء قراءة الردود» (backend audit/client_errors.py error_json; iOS AppErrorRow) ──

data class AppErrorRow(
    val id: Int,
    val code: String,
    val path: String,
    val endpoint: String,
    val platform: String,
    @SerializedName("app_version") val appVersion: String,
    val count: Int,
    @SerializedName("first_seen") val firstSeen: String,
    @SerializedName("last_seen") val lastSeen: String,
)

// ── «المطابقة الأسبوعية» (backend reporting/reconciliation.py for_admin; iOS ReconciliationReport) ──

data class ReconciliationThresholds(
    @SerializedName("wage_hours") val wageHours: Int,
    @SerializedName("support_days") val supportDays: Int,
)

data class ReconciliationReport(
    @SerializedName("week_start") val weekStart: String,
    @SerializedName("week_end") val weekEnd: String,
    val thresholds: ReconciliationThresholds,
    val counts: Map<String, Int>,
    val sections: Map<String, List<ReconciliationItem>>,
) {
    /** Every item that does not match yet, all sections together. */
    val total: Int get() = counts.values.sum()
}

data class ReconciliationItem(
    val section: String,
    val id: String,
    val date: String? = null,
    val business: NamedRef? = null,
    val programme: String,
    val amount: Long,
    @SerializedName("amount_display") val amountDisplay: String? = null,
    val status: String,
    @SerializedName("waiting_hours") val waitingHours: Int? = null,
    val reference: String,
    val detail: String,
    @SerializedName("worker_name") val workerName: String? = null,
)
