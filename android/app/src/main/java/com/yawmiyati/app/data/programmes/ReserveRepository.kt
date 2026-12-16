package com.yawmiyati.app.data.programmes

import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.ApiErrors
import com.yawmiyati.app.data.api.ProgrammeIdRequest
import com.yawmiyati.app.data.api.ProgrammesApi
import com.yawmiyati.app.data.api.ReserveAccountResponse
import com.yawmiyati.app.data.api.ReserveClaimAck
import com.yawmiyati.app.data.api.ReserveRefundResponse
import com.yawmiyati.app.data.api.ReserveSeatResponse
import com.yawmiyati.app.data.api.ReserveSummaryResponse
import com.yawmiyati.app.data.api.ReserveTransferNotice
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.formatArabicTime
import retrofit2.Response
import java.time.OffsetDateTime
import java.time.ZoneId
import java.util.Locale

/** «الرصيد المحجوز»: the business's reserved balance for supported days. */
class ReserveRepository(private val api: ProgrammesApi = ApiClient.programmesApi) {

    suspend fun summary(): SupportPaymentResult<ReserveSummaryResponse> = call { api.reserve() }

    suspend fun notifyTransfer(notice: ReserveTransferNotice): SupportPaymentResult<ReserveClaimAck> =
        call { api.notifyReserveTransfer(notice) }

    suspend fun requestRefund(programme: Int): SupportPaymentResult<ReserveRefundResponse> =
        call { api.requestReserveRefund(ProgrammeIdRequest(programme)) }

    /** Whether «الرصيد المحجوز» shows in «حسابي» (false on any error, e.g. 404 from an older server). */
    suspend fun visible(): Boolean = (summary() as? SupportPaymentResult.Success)?.data?.let(ReserveFormat::visible) ?: false

    private suspend fun <T> call(request: suspend () -> Response<T>): SupportPaymentResult<T> = try {
        val response = request()
        val body = response.body()
        if (response.isSuccessful && body != null) SupportPaymentResult.Success(body)
        else SupportPaymentResult.Error(ApiErrors.message(response.errorBody()?.string()), response.code())
    } catch (e: Exception) {
        SupportPaymentResult.Error(e.localizedMessage ?: "تعذّر الاتصال بالخادم")
    }
}

/** The text and rules of «الرصيد المحجوز» (same as iOS ReserveFormat). */
object ReserveFormat {
    private val GAZA: ZoneId = ZoneId.of("Asia/Gaza")

    /** Shown once the feature is on, or while the business still has a balance. */
    fun visible(s: ReserveSummaryResponse): Boolean = s.enabled || s.accounts.any { it.total.amount > 0 }

    /** The seat waiting for the business's transfer, if any. */
    fun openSeat(a: ReserveAccountResponse): ReserveSeatResponse? = a.seats.firstOrNull { it.status == "INVITED" }

    fun dueRefund(a: ReserveAccountResponse): ReserveRefundResponse? = a.refunds.firstOrNull { it.status == "DUE" }

    /** What is still to transfer: nothing once funded. */
    fun stillToPay(seat: ReserveSeatResponse): Long = if (seat.status == "INVITED") seat.requested.amount else 0

    /** "2026-12-16T16:00:00+00:00" → «١٦ ديسمبر ٢٠٢٦، ٦:٠٠ مساءً» in Gaza time. */
    fun moment(iso: String?): String {
        if (iso.isNullOrBlank()) return ""
        val local = runCatching { OffsetDateTime.parse(iso).atZoneSameInstant(GAZA).toLocalDateTime() }.getOrNull()
            ?: return formatArabicDate(iso.take(10))
        val time = String.format(Locale.ROOT, "%02d:%02d", local.hour, local.minute)
        return "${formatArabicDate(local.toLocalDate().toString())}، ${formatArabicTime(time)}"
    }

    /** 26050 agorot → "260.50": what is typed in a wallet app. */
    fun plain(agorot: Long): String =
        if (agorot % 100 == 0L) "${agorot / 100}" else "${agorot / 100}.${String.format(Locale.ROOT, "%02d", agorot % 100)}"

    /** "260", "٢٦٠٫٥" → agorot; null when it is not an amount. */
    fun agorot(text: String): Long? {
        val s = text.trim().map { c ->
            when {
                c in '٠'..'٩' -> '0' + (c - '٠')
                c == '٫' || c == ',' -> '.'
                else -> c
            }
        }.joinToString("")
        if (s.isEmpty() || !s.matches(Regex("""\d+(\.\d{1,2})?"""))) return null
        val parts = s.split(".")
        val minor = parts.getOrNull(1)?.padEnd(2, '0')?.toLong() ?: 0
        return parts[0].toLong() * 100 + minor
    }
}
