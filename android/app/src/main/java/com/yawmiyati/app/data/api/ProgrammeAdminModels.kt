package com.yawmiyati.app.data.api

import com.google.gson.GsonBuilder
import com.google.gson.annotations.SerializedName
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody

/**
 * «المؤسسات والبرامج» (admin): the JSON of backend programmes/admin_api.py and programmes/wathb_api.py, same shapes as
 * iOS ProgrammeModels.swift and API+WathbMoney.swift. Amounts are agorot, each with the server's Arabic display.
 */

data class InstitutionRef(
    val id: Int,
    val name: String,
    val kind: String,
    @SerializedName("kind_display") val kindDisplay: String,
)

data class InstitutionRow(
    val id: Int,
    val name: String,
    val kind: String,
    @SerializedName("kind_display") val kindDisplay: String,
    @SerializedName("members_count") val membersCount: Int? = null,
    @SerializedName("programmes_count") val programmesCount: Int? = null,
) {
    val ref: InstitutionRef get() = InstitutionRef(id, name, kind, kindDisplay)
}

data class InstitutionMember(
    val id: Int,
    val name: String,
    val email: String,
    val role: String,
    @SerializedName("role_display") val roleDisplay: String,
    val language: String,
    @SerializedName("is_active") val isActive: Boolean,
    @SerializedName("has_password") val hasPassword: Boolean,
)

data class InstitutionDetail(
    val id: Int,
    val name: String,
    val kind: String,
    @SerializedName("kind_display") val kindDisplay: String,
    val members: List<InstitutionMember>,
    val programmes: List<ProgrammeInfo>,
)

/** A member and their one-time set-password link: shown once, never stored. */
data class MemberLink(
    val member: InstitutionMember,
    @SerializedName("set_password_link") val setPasswordLink: String,
    @SerializedName("link_valid_hours") val linkValidHours: Int,
)

data class PayoutConsent(val at: String, val note: String)

data class ProgrammeMembership(
    val id: Int,
    @SerializedName("business_id") val businessId: Int,
    val name: String,
    @SerializedName("joined_on") val joinedOn: String,
    @SerializedName("left_on") val leftOn: String? = null,
    @SerializedName("weekly_cap") val weeklyCap: Int? = null,
    val capacity: Int? = null,
    /** The business agreed that the institution sees its support wallet in the payments file (absent from an older server). */
    @SerializedName("payout_wallet_consent") val payoutWalletConsent: PayoutConsent? = null,
)

data class ProgrammeInfo(
    val id: Int,
    val name: String,
    val institution: InstitutionRef,
    @SerializedName("funding_path") val fundingPath: String,
    @SerializedName("funding_path_display") val fundingPathDisplay: String,
    val category: String,
    @SerializedName("category_display") val categoryDisplay: String,
    @SerializedName("start_date") val startDate: String,
    @SerializedName("end_date") val endDate: String,
    val stage: String,
    @SerializedName("reference_daily_wage") val referenceDailyWage: MoneyAmount,
    @SerializedName("support_per_day") val supportPerDay: MoneyAmount,
    @SerializedName("operating_days_per_week") val operatingDaysPerWeek: Int,
    @SerializedName("support_budget") val supportBudget: MoneyAmount,
    val eligibility: String,
    @SerializedName("eligibility_display") val eligibilityDisplay: String,
    @SerializedName("share_payment_method") val sharePaymentMethod: String,
    val businesses: List<ProgrammeMembership>? = null,
    /** INSTITUTION or WATHB («وَثْب يدفع عنكم»); absent from an older server. */
    val payer: String? = null,
    @SerializedName("payer_display") val payerDisplay: String? = null,
    @SerializedName("cancelled_on") val cancelledOn: String? = null,
    /** The admin may cancel it before its start (any programme); absent from an older server. */
    @SerializedName("can_cancel") val canCancel: Boolean? = null,
) {
    val wathbPays: Boolean get() = payer == "WATHB" && fundingPath != "FUND"
    /** «إلغاء البرنامج قبل بدايته» shows only when the server sends can_cancel == true. */
    val showsCancel: Boolean get() = canCancel == true
    val isCancelled: Boolean get() = cancelledOn != null
}

data class SuggestedBusiness(
    val id: Int,
    val name: String,
    val capacity: Int,
    @SerializedName("supported_days_30") val supportedDays30: Int,
)

data class ProgrammeSummary(
    val stage: String,
    @SerializedName("week_number") val weekNumber: Int,
    @SerializedName("weeks_total") val weeksTotal: Int,
    val days: Days,
    @SerializedName("wages_paid") val wagesPaid: MoneyAmount,
    val workers: Workers,
    val businesses: Businesses,
    @SerializedName("support_due") val supportDue: MoneyAmount,
    @SerializedName("support_paid") val supportPaid: MoneyAmount,
    val budget: Budget,
    val weeks: List<Week>,
    val attention: Attention,
    /** A placement programme only: the portal dashboard's day numbers (recorded = unpaid + awaiting + disputed). */
    val placements: PlacementDays? = null,
) {
    data class PlacementDays(
        val recorded: Int = 0, val unpaid: Int = 0, val awaiting: Int = 0, val disputed: Int = 0,
        val verified: Int = 0, @SerializedName("other_proof") val otherProof: Int = 0,
        val absent: Int = 0, val excused: Int = 0, val open: Int = 0, val outside: Int = 0,
    )

    data class Days(
        val total: Int,
        val verified: Int,
        @SerializedName("other_proof") val otherProof: Int,
        val pending: Int,
        @SerializedName("awaiting_ack") val awaitingAck: Int,
        @SerializedName("open_dispute") val openDispute: Int,
    )

    data class Workers(
        val listed: Int,
        val worked: Int,
        @SerializedName("min_days") val minDays: Int,
        @SerializedName("max_days") val maxDays: Int,
    )

    data class Businesses(val active: Int, val participating: Int)

    data class Budget(val amount: Long, val display: String, val used: MoneyAmount, val percent: Int)

    data class Week(val number: Int, val start: String, @SerializedName("verified_days") val verifiedDays: Int)

    data class Attention(
        @SerializedName("open_disputes") val openDisputes: Int,
        @SerializedName("unpaid_lines") val unpaidLines: Int,
        @SerializedName("unconfirmed_payments") val unconfirmedPayments: Int,
        @SerializedName("not_received") val notReceived: Int,
        @SerializedName("awaiting_ack") val awaitingAck: Int,
    )
}

data class SimulatedWeek(
    @SerializedName("week_number") val weekNumber: Int,
    @SerializedName("week_start") val weekStart: String,
    @SerializedName("days_created") val daysCreated: Int,
    @SerializedName("workers_created") val workersCreated: Int,
)

/** «وَثْب يدفع عنكم»: the programme's balance for the admin (backend programmes/wathb_api.py detail_json). */
data class WathbMoney(val balance: Balance, val entries: List<Entry>, val payments: List<Payment>) {
    data class Balance(
        val budget: MoneyAmount,
        val incoming: MoneyAmount,
        val paid: MoneyAmount,
        val returned: MoneyAmount,
        @SerializedName("carried_out") val carriedOut: MoneyAmount,
        val held: MoneyAmount,
        @SerializedName("open_days") val openDays: MoneyAmount,
        @SerializedName("held_for_disputes") val heldForDisputes: MoneyAmount,
        val returnable: MoneyAmount,
        @SerializedName("spend_cap") val spendCap: MoneyAmount,
        @SerializedName("kept_for_next") val keptForNext: MoneyAmount,
        @SerializedName("funded_on") val fundedOn: String? = null,
        @SerializedName("cancelled_on") val cancelledOn: String? = null,
        @SerializedName("last_day") val lastDay: String,
        @SerializedName("closes_on") val closesOn: String,
        @SerializedName("return_deadline") val returnDeadline: String,
        @SerializedName("return_due") val returnDue: Boolean,
        val overdue: Boolean,
        @SerializedName("keep_for_next") val keepForNext: PayoutConsent? = null,
        @SerializedName("fee_line") val feeLine: String,
    )

    data class Entry(
        val id: Int,
        val kind: String,
        @SerializedName("kind_display") val kindDisplay: String,
        val amount: MoneyAmount,
        @SerializedName("on_date") val onDate: String,
        val reference: String,
        val note: String,
        @SerializedName("other_programme") val otherProgramme: NamedRef? = null,
        val voided: Boolean,
        @SerializedName("void_reason") val voidReason: String,
    )

    data class Payment(
        val id: Int,
        @SerializedName("work_date") val workDate: String,
        val business: NamedRef,
        val workers: Int,
        val amount: MoneyAmount,
        val reference: String,
        @SerializedName("business_status_display") val businessStatusDisplay: String,
    )
}

/** The demo service's reserve clock (backend reserve/demo.py state / advance). */
data class DemoClockState(
    @SerializedName("now_display") val nowDisplay: String,
    val next: Next? = null,
    val week: Week? = null,
    /** Only after a move: what was done. */
    val label: String? = null,
) {
    data class Next(
        val step: String,
        val label: String,
        val at: String,
        @SerializedName("at_display") val atDisplay: String,
    )

    data class Week(
        @SerializedName("first_day") val firstDay: String,
        @SerializedName("last_day") val lastDay: String,
        val status: String,
        @SerializedName("status_display") val statusDisplay: String,
        val seats: List<String>,
        val payouts: List<String>,
        @SerializedName("refunds_due") val refundsDue: Int,
    )
}

/** What the business's programme profile is after a save. */
data class ProgrammeProfile(
    val category: String,
    val capacity: Int? = null,
    @SerializedName("public_name_consent") val publicNameConsent: Boolean? = null,
    @SerializedName("support_wallet") val supportWallet: String? = null,
    @SerializedName("support_wallet_provider") val supportWalletProvider: String? = null,
)

/** GET app/rules/ (backend yawmiyati/app_rules.py): the labels and lists the server decides. */
data class AppRulesPayload(
    val labels: Map<String, Map<String, String>>? = null,
    val lists: Map<String, List<RuleOption>>? = null,
    val texts: Map<String, String>? = null,
    /** «فرص العمل الممتدة» (docs/PLACEMENTS.md): sent only while the server's PLACEMENTS_ENABLED is on. */
    val placements: PlacementsRules? = null,
)

data class RuleOption(val value: String, val label: String)

// ── requests ─────────────────────────────────────────────────────────────────────

data class InstitutionCreateRequest(val name: String, val kind: String)

data class MemberCreateRequest(val name: String, val email: String, val role: String, val language: String = "ar")

data class ProgrammeCreateRequest(
    val name: String,
    val institution: Int,
    @SerializedName("funding_path") val fundingPath: String,
    val category: String,
    @SerializedName("start_date") val startDate: String,
    @SerializedName("end_date") val endDate: String,
    @SerializedName("reference_daily_wage") val referenceDailyWage: Long,
    @SerializedName("support_per_day") val supportPerDay: Long,
    @SerializedName("operating_days_per_week") val operatingDaysPerWeek: Int,
    @SerializedName("support_budget") val supportBudget: Long,
    /** "WATHB" for «وَثْب يدفع عنكم»; null (left out) for the institution paying itself. */
    val payer: String? = null,
)

/** Only the fields that changed are sent (null is left out). */
data class ProgrammePatchRequest(
    val name: String? = null,
    val category: String? = null,
    @SerializedName("start_date") val startDate: String? = null,
    @SerializedName("end_date") val endDate: String? = null,
    @SerializedName("reference_daily_wage") val referenceDailyWage: Long? = null,
    @SerializedName("support_per_day") val supportPerDay: Long? = null,
    @SerializedName("operating_days_per_week") val operatingDaysPerWeek: Int? = null,
    @SerializedName("support_budget") val supportBudget: Long? = null,
) {
    val isEmpty: Boolean get() = this == ProgrammePatchRequest()
}

data class BusinessIdsRequest(@SerializedName("business_ids") val businessIds: List<Int>)

/** left_on left out: the server ends it today. */
data class LeaveRequest(@SerializedName("left_on") val leftOn: String? = null)

data class SimulateWeekRequest(val programme: Int)

data class DemoClockRequest(val programme: Int)

data class MoneyEntryRequest(
    val amount: Long,
    @SerializedName("on_date") val onDate: String,
    val reference: String,
    val note: String? = null,
)

data class CarryRequest(@SerializedName("to_programme") val toProgramme: Int, val amount: Long)

/** capacity null clears it, so every key is always sent (null included). */
data class ProgrammeProfileRequest(
    val category: String,
    val capacity: Int?,
    @SerializedName("public_name_consent") val publicNameConsent: Boolean,
    @SerializedName("support_wallet") val supportWallet: String,
    @SerializedName("support_wallet_provider") val supportWalletProvider: String,
) {
    fun json(): String = WITH_NULLS.toJson(this)
    fun body(): RequestBody = json().toRequestBody("application/json; charset=UTF-8".toMediaType())

    private companion object {
        val WITH_NULLS = GsonBuilder().serializeNulls().create()
    }
}
