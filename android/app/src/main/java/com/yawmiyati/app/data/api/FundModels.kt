package com.yawmiyati.app.data.api

import com.google.gson.annotations.SerializedName

/**
 * «صندوق وَثْب»: the JSON of backend fund/admin_api.py (/api/v1/admin/fund/), same shapes as iOS FundModels.swift.
 * ILS amounts are agorot with an Arabic display; donation amounts are minor units of their currency ("25.00 USD").
 * What iOS reads as optional is nullable here; everything else must be sent (a missing amount is never read as 0).
 */

data class FundAmount(
    val amount: Long,
    val currency: String? = null,
    val display: String,
)

data class FundCampaign(
    val id: Int,
    @SerializedName("title_ar") val titleAr: String,
    @SerializedName("title_en") val titleEn: String,
    val kind: String,
    @SerializedName("kind_display") val kindDisplay: String,
    val status: String,
    @SerializedName("status_display") val statusDisplay: String,
    @SerializedName("chuffed_url") val chuffedUrl: String,
    val currency: String,
    @SerializedName("display_target") val displayTarget: FundAmount,
    @SerializedName("start_date") val startDate: String? = null,
    @SerializedName("donations_count") val donationsCount: Int,
    val raised: FundAmount,
)

data class FundDonor(
    val email: String,
    @SerializedName("first_name") val firstName: String,
    val language: String,
)

data class FundDonation(
    val id: Int,
    @SerializedName("campaign_id") val campaignId: Int,
    val campaign: String,
    val source: String,
    @SerializedName("source_display") val sourceDisplay: String,
    val amount: FundAmount,
    val converted: FundAmount? = null,
    @SerializedName("donated_at") val donatedAt: String,
    val donor: FundDonor,
    val category: String,
    @SerializedName("category_display") val categoryDisplay: String,
    @SerializedName("category_source") val categorySource: String,
    val state: String,
    @SerializedName("transfer_id") val transferId: Int? = null,
    @SerializedName("ils_received") val ilsReceived: FundAmount? = null,
    @SerializedName("has_reference") val hasReference: Boolean,
    // Direct donations (optional: a server before them sends none of these). campaign_id is 0 for a direct one.
    val direct: Boolean? = null,
    @SerializedName("wallet_reference") val walletReference: String? = null,
    val fee: FundAmount? = null,
    val reversed: Boolean? = null,
    @SerializedName("reversal_reason") val reversalReason: String? = null,
    @SerializedName("can_reverse") val canReverse: Boolean? = null,
) {
    val isDirect: Boolean get() = direct == true
    val isReversed: Boolean get() = reversed == true
}

data class FundTransfer(
    val id: Int,
    @SerializedName("received_on") val receivedOn: String,
    @SerializedName("ils_received") val ilsReceived: FundAmount,
    @SerializedName("bank_reference") val bankReference: String,
    @SerializedName("donations_count") val donationsCount: Int,
    val direct: Boolean? = null,
    // The crypto route (Chuffed → crypto → a broker in Gaza → the fund's wallet): all optional, absent on older servers.
    val currency: String? = null,
    @SerializedName("crypto_transaction_id") val cryptoTransactionId: String? = null,
    @SerializedName("crypto_asset") val cryptoAsset: String? = null,
    @SerializedName("crypto_amount") val cryptoAmount: String? = null,
    @SerializedName("broker_rate") val brokerRate: FundAmount? = null,
    @SerializedName("broker_fee") val brokerFee: FundAmount? = null,
    @SerializedName("broker_receipt_reference") val brokerReceiptReference: String? = null,
) {
    val hasRoute: Boolean
        get() = listOf(cryptoTransactionId, cryptoAsset, cryptoAmount, brokerReceiptReference).any { !it.isNullOrEmpty() } ||
            brokerRate != null || brokerFee != null
}

data class FundCategoryOption(val value: String, val label: String)

data class DirectDonationOptions(val categories: List<FundCategoryOption>)

/** «تسجيل تبرع مباشر»: money that reached the fund's wallet without Chuffed. A null original is left out. */
data class DirectDonationRequest(
    @SerializedName("ils_received") val ilsReceived: Long,
    @SerializedName("received_on") val receivedOn: String,
    val email: String,
    @SerializedName("first_name") val firstName: String,
    val category: String,
    @SerializedName("wallet_reference") val walletReference: String,
    @SerializedName("original_amount") val originalAmount: Long?,
    @SerializedName("original_currency") val originalCurrency: String?,
    val fee: Long,
)

data class FundPoolEntry(
    val id: Int,
    val kind: String,
    @SerializedName("kind_display") val kindDisplay: String,
    val amount: FundAmount,
    @SerializedName("donation_id") val donationId: Int? = null,
    val programme: String? = null,
    @SerializedName("week_start") val weekStart: String? = null,
    @SerializedName("created_at") val createdAt: String,
)

data class FundPool(
    val category: String,
    val label: String,
    val balance: FundAmount,
    val entries: List<FundPoolEntry>,
)

data class FundShortfall(
    val id: Int,
    val programme: String,
    @SerializedName("week_start") val weekStart: String,
    val amount: FundAmount,
)

data class FundPools(
    val categories: List<FundPool>,
    val unassigned: FundAmount,
    @SerializedName("unassigned_count") val unassignedCount: Int,
    @SerializedName("in_transit") val inTransit: Transit,
    val fees: FundAmount,
    @SerializedName("fee_percent") val feePercent: Int,
    val shortfalls: List<FundShortfall>,
) {
    data class Transit(val count: Int, @SerializedName("by_currency") val byCurrency: List<FundAmount>)
}

data class FundOutboxEmail(
    val id: Int,
    @SerializedName("to_email") val toEmail: String,
    val subject: String,
    val body: String,
    val kind: String,
    @SerializedName("donation_id") val donationId: Int? = null,
    @SerializedName("created_at") val createdAt: String,
    // Sending (optional: a server before it sends none of these).
    val status: String? = null,
    @SerializedName("status_display") val statusDisplay: String? = null,
    val attempts: Int? = null,
    @SerializedName("sent_at") val sentAt: String? = null,
    @SerializedName("last_error") val lastError: String? = null,
    @SerializedName("can_resend") val canResend: Boolean? = null,
)

/** Whether anything leaves the server now, and if not why (names the variables). */
data class OutboxSending(val sending: Boolean, val problem: String)

data class TestEmailRequest(val to: String)

/** «رسالة تجريبية»: the provider's answer in plain Arabic. */
data class TestEmailResult(
    val ok: Boolean,
    val message: String,
    @SerializedName("provider_answer") val providerAnswer: String,
)

/** GET and PATCH admin/fund/settings/ (all three sent back). */
data class FundSettingsData(
    @SerializedName("fee_percent") val feePercent: Int,
    /** «مهلة الفئة»: hours after the donation (1–168). */
    @SerializedName("fallback_hours") val fallbackHours: Int,
    /**
     * Agorot per whole unit of a campaign currency (320 = 3.20 ₪ per dollar), for the thank-you email's estimate until
     * the first transfer in that currency (0–100000).
     */
    @SerializedName("estimated_rate_agorot") val estimatedRateAgorot: Int,
)

// ── requests ──

data class CampaignCreateRequest(
    @SerializedName("title_ar") val titleAr: String,
    @SerializedName("title_en") val titleEn: String,
    val kind: String,
    val currency: String,
    @SerializedName("display_target") val displayTarget: Long,
    @SerializedName("chuffed_url") val chuffedUrl: String,
)

data class StatusRequest(val status: String)
data class CategoryRequest(val category: String)

/** One of donation_ids or all_in_transit; the crypto route is optional (a null is left out of the JSON). */
data class TransferCreateRequest(
    @SerializedName("received_on") val receivedOn: String,
    @SerializedName("ils_received") val ilsReceived: Long,
    @SerializedName("bank_reference") val bankReference: String,
    @SerializedName("donation_ids") val donationIds: List<Int>?,
    @SerializedName("all_in_transit") val allInTransit: Boolean?,
    @SerializedName("crypto_transaction_id") val cryptoTransactionId: String? = null,
    @SerializedName("crypto_asset") val cryptoAsset: String? = null,
    @SerializedName("crypto_amount") val cryptoAmount: String? = null,
    @SerializedName("broker_rate_agorot") val brokerRateAgorot: Long? = null,
    @SerializedName("broker_fee_agorot") val brokerFeeAgorot: Long? = null,
    @SerializedName("broker_receipt_reference") val brokerReceiptReference: String? = null,
)

data class SimulateDonationRequest(
    val email: String,
    @SerializedName("first_name") val firstName: String,
    val amount: Long,
    val currency: String,
    val category: String,
)

// ── the weekly check («فحص الأربعاء») ──

data class CheckWaitingProgramme(
    @SerializedName("programme_id") val programmeId: Int,
    val name: String,
    val institution: String? = null,
    val quorum: FundAmount,
    @SerializedName("checks_waited") val checksWaited: Int,
    @SerializedName("coverage_percent") val coveragePercent: Int? = null,
    @SerializedName("would_activate") val wouldActivate: Boolean? = null,
)

data class CheckPreviewCategory(
    val category: String,
    @SerializedName("category_display") val categoryDisplay: String,
    val balance: FundAmount,
    val note: String,
    val waiting: List<CheckWaitingProgramme>,
    @SerializedName("would_reserve") val wouldReserve: FundAmount,
    @SerializedName("balance_after") val balanceAfter: FundAmount,
)

data class CheckPreview(
    @SerializedName("target_week") val targetWeek: String,
    @SerializedName("can_run_now") val canRunNow: Boolean,
    @SerializedName("demo_mode") val demoMode: Boolean,
    @SerializedName("check_time") val checkTime: String,
    val categories: List<CheckPreviewCategory>,
)

data class CheckLogCategory(
    val category: String,
    @SerializedName("category_display") val categoryDisplay: String,
    @SerializedName("balance_before") val balanceBefore: FundAmount,
    val reserved: FundAmount,
    @SerializedName("balance_after") val balanceAfter: FundAmount,
    val chosen: List<Int>,
    val waiting: List<CheckWaitingProgramme>,
    val note: String,
)

data class CheckRecord(
    val id: Int,
    @SerializedName("target_week") val targetWeek: String,
    @SerializedName("trigger_display") val triggerDisplay: String,
    @SerializedName("run_at") val runAt: String,
    val categories: List<CheckLogCategory>,
)

/** weekStart (a Saturday): the demo service only; null is left out. */
data class CheckRunRequest(@SerializedName("week_start") val weekStart: String?)

data class QuorumBusiness(
    @SerializedName("business_id") val businessId: Int,
    val name: String,
    val capacity: Int,
    val days: Int,
    @SerializedName("worker_days") val workerDays: Int,
)

data class QuorumDetails(
    @SerializedName("support_per_day") val supportPerDay: FundAmount,
    @SerializedName("operating_days") val operatingDays: Int,
    @SerializedName("worker_days") val workerDays: Int,
    val businesses: List<QuorumBusiness>,
)

data class FundWeek(
    val id: Int,
    @SerializedName("week_start") val weekStart: String,
    @SerializedName("week_end") val weekEnd: String,
    val status: String,
    @SerializedName("status_display") val statusDisplay: String,
    val reserved: FundAmount,
    val held: FundAmount,
    val due: FundAmount,
    val paid: FundAmount,
    val released: FundAmount,
    @SerializedName("settles_on") val settlesOn: String,
)

data class FundProgrammeStatus(
    val state: String,
    @SerializedName("state_display") val stateDisplay: String,
    @SerializedName("target_week") val targetWeek: String,
    val quorum: FundAmount,
    @SerializedName("quorum_details") val quorumDetails: QuorumDetails,
    @SerializedName("checks_waited") val checksWaited: Int,
    @SerializedName("category_balance") val categoryBalance: FundAmount,
    val weeks: List<FundWeek>,
)

data class FundLinePayment(
    val amount: FundAmount,
    val reference: String,
    @SerializedName("business_status") val businessStatus: String,
)

data class FundLine(
    val id: String,
    val business: String,
    @SerializedName("verified_days") val verifiedDays: Int,
    @SerializedName("adjustment_days") val adjustmentDays: Int,
    @SerializedName("amount_due") val amountDue: FundAmount,
    val status: String,
    val payment: FundLinePayment? = null,
    @SerializedName("can_pay") val canPay: Boolean,
)

data class FundWeekDetail(
    val id: Int,
    @SerializedName("week_start") val weekStart: String,
    @SerializedName("week_end") val weekEnd: String,
    val status: String,
    @SerializedName("status_display") val statusDisplay: String,
    val reserved: FundAmount,
    val held: FundAmount,
    val due: FundAmount,
    val paid: FundAmount,
    val released: FundAmount,
    @SerializedName("settles_on") val settlesOn: String,
    @SerializedName("programme_id") val programmeId: Int,
    val programme: String,
    val lines: List<FundLine>,
)

// ── daily support payments («الدفع اليومي») ──

data class DailyWorker(
    @SerializedName("assignment_id") val assignmentId: String,
    val name: String,
    val status: String,
    @SerializedName("status_display") val statusDisplay: String,
    val call: Call? = null,
    /** The worker's evening reminder SMS, when one was queued (absent from a server before SMS). */
    @SerializedName("reminder_sms") val reminderSms: ReminderSms? = null,
) {
    data class Call(val name: String, val phone: String)

    data class ReminderSms(
        val state: String,
        @SerializedName("delivery_status") val deliveryStatus: String,
        val display: String,
        val failed: Boolean,
    )
}

data class BusinessDayInfo(
    val key: String,
    val programme: Ref,
    val business: Business,
    val date: String,
    val state: String,
    @SerializedName("state_display") val stateDisplay: String,
    val confirmed: Int,
    val counted: Int,
    @SerializedName("workers_total") val workersTotal: Int,
    val rate: FundAmount,
    val amount: FundAmount,
    val wallet: Wallet? = null,
    val payment: Paid? = null,
    /** Why a ready day cannot be paid now (e.g. «يتجاوز المبلغ المحجوز لهذا الأسبوع»). */
    @SerializedName("blocked_reason") val blockedReason: String? = null,
    val workers: List<DailyWorker>,
) {
    data class Ref(val id: Int, val name: String)
    data class Business(val id: Int, val name: String, val capacity: Int? = null)
    data class Wallet(val number: String, val provider: String)

    data class Paid(
        val reference: String,
        @SerializedName("recorded_at") val recordedAt: String,
        /** The business's answer (absent from an older server): PENDING / CONFIRMED / NOT_RECEIVED. */
        @SerializedName("business_status") val businessStatus: String? = null,
        @SerializedName("business_status_display") val businessStatusDisplay: String? = null,
        /** For «تم الحل» (absent from an older server). */
        val id: Int? = null,
        @SerializedName("admin_resolved_at") val adminResolvedAt: String? = null,
        @SerializedName("admin_resolution_notes") val adminResolutionNotes: String? = null,
    ) {
        /** «لم يصلني» still open: the admin can mark it resolved. */
        val canResolve: Boolean get() = id != null && businessStatus == "NOT_RECEIVED" && adminResolvedAt == null
    }
}

data class DailyGroup(val date: String, val days: List<BusinessDayInfo>)

data class DailyPayRequest(val programme: Int, val business: Int, val date: String, val reference: String)
data class AbsentRequest(val assignment: String)
data class NotesRequest(val notes: String)
