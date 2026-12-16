package com.yawmiyati.app.data.api

import com.google.gson.annotations.SerializedName

/** «الرصيد المحجوز» (backend reserve/business_api.py). Amounts in agorot with the server's display. */
data class MoneyAmount(val amount: Long, val display: String)

data class NamedRef(val id: Int, val name: String)

data class ReserveSummaryResponse(
    val enabled: Boolean,
    val merchant: ReserveMerchant,
    val accounts: List<ReserveAccountResponse> = emptyList(),
)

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
