package com.yawmiyati.app.data.api

import com.google.gson.annotations.SerializedName

/**
 * «الرصيد المحجوز» for the admin (backend reserve/admin_api.py, same shapes as iOS API+Reserve.swift). Amounts in
 * agorot with the server's display; times in ISO, shown in Gaza time.
 */

/**
 * A button the server offers (a single or batch payout through the provider), with its confirmation. One with a
 * [code] is Jawwal Pay's transfer code for one payout: the app opens [url] in the dialer (none on the demo service,
 * which then sends [note] instead) and never posts it.
 */
data class ServerAction(
    val key: String,
    val label: String,
    val confirm: String? = null,
    val style: String? = null,
    val url: String? = null,
    val code: String? = null,
    val note: String? = null,
)

/** What the server says after a [ServerAction] ran. */
data class ServerActionResult(val message: String)

// ── top-ups ────────────────────────────────────────────────────────────────────

data class ReserveClaim(
    val id: Int,
    val business: NamedRef,
    val programme: NamedRef,
    val amount: MoneyAmount,
    val reference: String,
    @SerializedName("source_wallet") val sourceWallet: String,
    val status: String,
    @SerializedName("created_at") val createdAt: String,
)

data class ReserveTopUp(
    val id: Int,
    val business: NamedRef,
    val programme: NamedRef,
    @SerializedName("amount_sent") val amountSent: MoneyAmount,
    val fee: MoneyAmount,
    @SerializedName("amount_credited") val amountCredited: MoneyAmount,
    @SerializedName("received_on") val receivedOn: String,
    val reference: String,
    @SerializedName("source_wallet") val sourceWallet: String,
    @SerializedName("source_provider") val sourceProvider: String,
    val voided: Boolean,
    @SerializedName("void_reason") val voidReason: String,
)

data class ReserveTopUps(val claims: List<ReserveClaim>, val topups: List<ReserveTopUp>)

data class ReserveTopUpResult(val topup: ReserveTopUp)

data class ReserveTopUpRequest(
    val business: Int,
    val programme: Int,
    @SerializedName("amount_sent") val amountSent: Long,
    val fee: Long,
    @SerializedName("received_on") val receivedOn: String,
    val reference: String,
    @SerializedName("source_wallet") val sourceWallet: String,
    @SerializedName("source_provider") val sourceProvider: String,
    /** The «أعلمنا بتحويلك» it matches (left out when none). */
    val claim: Int? = null,
)

// ── payouts ───────────────────────────────────────────────────────────────────

data class ReservePayout(
    val id: Int,
    val status: String,
    @SerializedName("status_display") val statusDisplay: String,
    /** "support" or "business" when SHORT. */
    @SerializedName("short_reason") val shortReason: String,
    @SerializedName("work_date") val workDate: String,
    val programme: NamedRef,
    val business: NamedRef,
    val worker: PayoutWorker,
    val wage: MoneyAmount,
    @SerializedName("business_share") val businessShare: MoneyAmount,
    @SerializedName("support_share") val supportShare: MoneyAmount,
    @SerializedName("payee_wallet") val payeeWallet: String,
    @SerializedName("payee_provider") val payeeProvider: String,
    @SerializedName("payee_provider_name") val payeeProviderName: String,
    @SerializedName("due_at") val dueAt: String,
    val overdue: Boolean,
    @SerializedName("wage_status") val wageStatus: String,
    @SerializedName("dispute_open") val disputeOpen: Boolean? = null,
    @SerializedName("decision_note") val decisionNote: String? = null,
    /** Provider buttons the server offers for this payout (none until a provider is on). */
    val actions: List<ServerAction>? = null,
    val transfers: List<PayoutTransfer>,
)

data class PayoutWorker(val id: String?, val name: String)

data class PayoutTransfer(
    val reference: String,
    val fee: MoneyAmount,
    @SerializedName("sent_at") val sentAt: String,
    val failed: Boolean,
    @SerializedName("failed_reason") val failedReason: String,
)

// ── weeks ─────────────────────────────────────────────────────────────────────

data class ReserveWeekRow(
    val id: Int,
    val programme: NamedRef,
    @SerializedName("first_day") val firstDay: String,
    @SerializedName("last_day") val lastDay: String,
    @SerializedName("work_days") val workDays: Int,
    val status: String,
    @SerializedName("status_display") val statusDisplay: String,
    val deadline: String,
    @SerializedName("replacement_deadline") val replacementDeadline: String,
    @SerializedName("closes_at") val closesAt: String,
    @SerializedName("support_reserved") val supportReserved: MoneyAmount,
    @SerializedName("support_used") val supportUsed: MoneyAmount,
    val seats: List<ReserveSeatResponse>,
)

// ── reconciliation ────────────────────────────────────────────────────────────

data class MoneyAccountRow(
    val id: Int,
    val name: String,
    val kind: String,
    @SerializedName("kind_display") val kindDisplay: String,
    val last4: String,
    val active: Boolean,
    @SerializedName("last_balance") val lastBalance: MoneyAmount?,
    @SerializedName("last_as_of") val lastAsOf: String?,
)

data class ReserveCount(
    val id: Int,
    @SerializedName("as_of") val asOf: String,
    @SerializedName("app_total") val appTotal: MoneyAmount,
    @SerializedName("snapshot_total") val snapshotTotal: MoneyAmount,
    val difference: MoneyAmount,
    val matches: Boolean,
    val note: String,
    val snapshots: List<CountSnapshot>,
)

data class CountSnapshot(val account: String, val balance: MoneyAmount)

data class ReserveReconciliation(
    val holdings: Map<String, MoneyAmount>,
    val due: ReconciliationDue,
    val accounts: List<MoneyAccountRow>,
    val counts: List<ReserveCount>,
) {
    /** Keys stay as the server sends them. */
    fun holding(key: String): MoneyAmount? = holdings[key]
}

data class ReconciliationDue(
    @SerializedName("reconcile_weeks") val reconcileWeeks: List<ReconcileWeek>,
    @SerializedName("payouts_overdue") val payoutsOverdue: Int,
    @SerializedName("payouts_short") val payoutsShort: Int,
    @SerializedName("refunds_overdue") val refundsOverdue: Int,
)

data class ReconcileWeek(
    val id: Int,
    /** The programme's name. */
    val programme: String,
    @SerializedName("closed_at") val closedAt: String,
    val overdue: Boolean,
)

data class OperatingAck(val id: Int, val kind: String, val amount: MoneyAmount)

/** The admin's rule sentences (fees, deadlines), and the batch payout buttons the server offers. */
data class ReserveRules(
    val texts: Map<String, String>,
    @SerializedName("payout_batch_actions") val payoutBatchActions: List<ServerAction>? = null,
)

// ── requests ──────────────────────────────────────────────────────────────────

data class ReasonRequest(val reason: String)
data class NoteRequest(val note: String)
/** via "jawwal_ussd": sent through Jawwal Pay's transfer code, where the reference is optional (left out when null). */
data class ReferenceFeeRequest(val reference: String, val fee: Long, val via: String? = null)
data class DecisionRequest(val decision: String, val note: String)
data class RefundSentRequest(
    val reference: String,
    val fee: Long,
    @SerializedName("destination_wallet") val destinationWallet: String?,
)
data class AccountBalance(val account: Int, val balance: Long)
data class CountRequest(val balances: List<AccountBalance>, val note: String)
data class MoneyAccountRequest(val name: String, val kind: String, val last4: String)
data class OperatingRequest(val kind: String, val amount: Long, val reference: String, val note: String)
