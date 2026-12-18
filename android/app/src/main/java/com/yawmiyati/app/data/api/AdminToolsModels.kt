package com.yawmiyati.app.data.api

import com.google.gson.JsonElement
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

// ── «مشاكل دفعات الدعم» (backend programmes/api.py AdminSupportPaymentIssuesView; iOS SupportPaymentIssue) ──

/** One «لم أستلمها» report: the business's support payment, the business, and the admin's closing. */
data class SupportPaymentIssue(
    val id: String,
    val business: String,
    val institution: String,
    val programme: String? = null,
    @SerializedName("week_number") val weekNumber: Int,
    @SerializedName("week_start") val weekStart: String,
    @SerializedName("week_end") val weekEnd: String,
    /** Agorot. */
    val amount: Long,
    @SerializedName("amount_display") val amountDisplay: String,
    val reference: String? = null,
    @SerializedName("recorded_at") val recordedAt: String,
    /** When the business pressed «لم أستلمها». */
    @SerializedName("responded_at") val respondedAt: String? = null,
    @SerializedName("resolved_at") val resolvedAt: String? = null,
    @SerializedName("resolution_notes") val resolutionNotes: String = "",
) {
    val isOpen: Boolean get() = resolvedAt == null
}

data class SupportPaymentIssueResolved(
    val id: String,
    @SerializedName("resolved_at") val resolvedAt: String,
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

// ── «الرسائل النصية» (backend sms/admin_api.py; iOS API+Sms.swift) ──

data class SmsAccount(
    val credits: String,
    @SerializedName("credits_low") val creditsLow: Boolean,
    @SerializedName("webhook_state") val webhookState: String,
    @SerializedName("webhook_display") val webhookDisplay: String,
    @SerializedName("checked_at") val checkedAt: String? = null,
    val error: String,
)

/** A count of the last 7 days: by sending [state] or by delivery [status]. */
data class SmsCount(
    val state: String? = null,
    val status: String? = null,
    val display: String,
    val count: Int,
)

data class SmsCounts(
    val states: List<SmsCount>,
    val deliveries: List<SmsCount>,
)

/** Phone codes against the global cap. */
data class SmsPhoneCodes(
    @SerializedName("last_hour") val lastHour: Int,
    @SerializedName("last_24h") val last24h: Int,
    @SerializedName("hourly_cap") val hourlyCap: Int,
    @SerializedName("daily_cap") val dailyCap: Int,
)

data class SmsSummary(
    val enabled: Boolean,
    val problem: String,
    val configured: Boolean,
    val sender: String,
    @SerializedName("wage_reminders") val wageReminders: Boolean,
    @SerializedName("low_credit_threshold") val lowCreditThreshold: Int,
    @SerializedName("can_connect_webhook") val canConnectWebhook: Boolean,
    val account: SmsAccount,
    @SerializedName("last_7_days") val last7Days: SmsCounts,
    /** Absent from a server before it. */
    @SerializedName("phone_codes") val phoneCodes: SmsPhoneCodes? = null,
)

data class SmsMessageInfo(
    val id: Int,
    val phone: String,
    val purpose: String,
    @SerializedName("purpose_display") val purposeDisplay: String,
    val state: String,
    @SerializedName("state_display") val stateDisplay: String,
    @SerializedName("delivery_status") val deliveryStatus: String,
    @SerializedName("delivery_display") val deliveryDisplay: String,
    val attempts: Int,
    @SerializedName("last_error") val lastError: String,
    @SerializedName("created_at") val createdAt: String,
    @SerializedName("sent_at") val sentAt: String? = null,
    @SerializedName("delivery_reported_at") val deliveryReportedAt: String? = null,
    @SerializedName("can_resend") val canResend: Boolean? = null,
    @SerializedName("resend_of") val resendOf: Int? = null,
)

data class SmsResendRequest(@SerializedName("confirm_unknown") val confirmUnknown: Boolean)

data class SmsTestResult(
    val ok: Boolean,
    val message: String,
)

data class SmsPreviewRequest(val text: String)

/** HotSMS's values as it gives them (a number, a string, a yes/no): read with SmsRules.loose. */
data class SmsPreview(
    val characters: Int,
    val segments: JsonElement? = null,
    val cost: JsonElement? = null,
    @SerializedName("can_send") val canSend: JsonElement? = null,
)

data class SmsConnectResult(
    @SerializedName("test_ok") val testOk: Boolean,
    val message: String,
)

// ── The wallet of a wage (backend accounts/wage_wallet_api.py; iOS API+Wallet.swift) ──

data class PayableAssignment(
    val assignment: String,
    @SerializedName("job_title") val jobTitle: String,
    val business: String,
    @SerializedName("work_date") val workDate: String,
    @SerializedName("wage_status") val wageStatus: String? = null,
    @SerializedName("worker_wallet") val workerWallet: String,
    @SerializedName("worker_wallet_provider_name") val workerWalletProviderName: String,
)

data class PayeeWalletRequest(
    val provider: String,
    val wallet: String,
    val note: String,
)

data class PayeeWalletResult(
    @SerializedName("worker_wallet") val workerWallet: String,
    @SerializedName("worker_wallet_provider_name") val workerWalletProviderName: String,
)
