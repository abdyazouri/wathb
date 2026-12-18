package com.yawmiyati.app.data.api

import com.google.gson.annotations.SerializedName

/** «الرصيد المحجوز» (backend reserve/business_api.py). Amounts in agorot with the server's display. */
data class MoneyAmount(val amount: Long, val display: String)

data class NamedRef(val id: Int, val name: String)

data class ReserveSummaryResponse(
    val enabled: Boolean,
    /** The server decides whether the business sees «الرصيد المحجوز» (the setting, its programme, money left). */
    val show: Boolean = false,
    val merchant: ReserveMerchant,
    val accounts: List<ReserveAccountResponse> = emptyList(),
    /** Every rule sentence (deadlines, fees) comes from the server (backend reserve/texts.py). */
    val texts: Map<String, String>? = null,
) {
    fun text(key: String): String = texts?.get(key).orEmpty()
}

data class ReserveMerchant(val wallet: String, val provider: String)

data class ReserveAccountResponse(
    val id: Int,
    val programme: NamedRef,
    val free: MoneyAmount,
    val committed: MoneyAmount,
    val held: MoneyAmount,
    val total: MoneyAmount,
    val seats: List<ReserveSeatResponse> = emptyList(),
    val refunds: List<ReserveRefundResponse> = emptyList(),
    val entries: List<ReserveEntryResponse> = emptyList(),
    /** «أعيدوا رصيدي»: the confirmation with the amount, deadline and fee, from the server. */
    @SerializedName("refund_confirm") val refundConfirm: String? = null,
)

data class ReserveSeatResponse(
    val id: Int,
    @SerializedName("week_id") val weekId: Int,
    val programme: NamedRef,
    @SerializedName("first_day") val firstDay: String,
    @SerializedName("last_day") val lastDay: String,
    @SerializedName("work_days") val workDays: Int,
    val capacity: Int,
    val share: MoneyAmount,
    val requested: MoneyAmount,
    val committed: MoneyAmount,
    val used: MoneyAmount,
    val status: String,
    @SerializedName("status_display") val statusDisplay: String,
    val deadline: String,
    @SerializedName("week_status") val weekStatus: String,
    val replacement: Boolean,
    /** Present in the admin's week list. */
    val business: NamedRef? = null,
)

data class ReserveRefundResponse(
    val id: Int,
    val amount: MoneyAmount,
    val fee: MoneyAmount,
    val status: String,
    @SerializedName("status_display") val statusDisplay: String,
    val reason: String,
    @SerializedName("due_by") val dueBy: String?,
    @SerializedName("destination_wallet") val destinationWallet: String,
    @SerializedName("destination_provider") val destinationProvider: String,
    val reference: String,
    @SerializedName("sent_at") val sentAt: String?,
    val overdue: Boolean,
    /** Present in the admin's list. */
    val business: NamedRef? = null,
    val programme: NamedRef? = null,
)

data class ReserveEntryResponse(
    val id: Int,
    val kind: String,
    @SerializedName("kind_display") val kindDisplay: String,
    val amount: MoneyAmount,
    val at: String,
)

data class ReserveTransferNotice(
    val programme: Int,
    val amount: Long,
    val reference: String,
    @SerializedName("source_wallet") val sourceWallet: String,
)

data class ReserveClaimAck(val id: Int, val status: String)

data class ProgrammeIdRequest(val programme: Int)
