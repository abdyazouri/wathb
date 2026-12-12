package com.yawmiyati.app.data.programmes

import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.ApiErrors
import com.yawmiyati.app.data.api.DailySupportResponse
import com.yawmiyati.app.data.api.ProgrammesApi
import com.yawmiyati.app.data.api.SupportPaymentResponse
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.formatArabicDayRange
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicNumerals
import retrofit2.Response
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId

sealed class SupportPaymentResult<out T> {
    data class Success<T>(val data: T) : SupportPaymentResult<T>()
    /** [code] is the HTTP status (409 already answered, 404 not found), 0 for a network failure. */
    data class Error(val message: String, val code: Int = 0) : SupportPaymentResult<Nothing>()
}

/** «دفعات الدعم»: what an institution recorded, the Wathb fund's daily support, and the business's answer. */
class SupportPaymentRepository(private val api: ProgrammesApi = ApiClient.programmesApi) {

    suspend fun list(): SupportPaymentResult<List<SupportPaymentResponse>> = call { api.listSupportPayments() }

    suspend fun confirm(id: String): SupportPaymentResult<SupportPaymentResponse> =
        call { api.confirmSupportPayment(id) }

    suspend fun notReceived(id: String): SupportPaymentResult<SupportPaymentResponse> =
        call { api.reportSupportPaymentNotReceived(id) }

    /** Daily support from the Wathb fund; an error (e.g. 404 from an older server) is the caller's to ignore. */
    suspend fun listDaily(): SupportPaymentResult<List<DailySupportResponse>> = call { api.listDailySupport() }

    suspend fun confirmDaily(paymentId: Int): SupportPaymentResult<DailySupportResponse> =
        call { api.confirmDailySupport(paymentId) }

    suspend fun dailyNotReceived(paymentId: Int): SupportPaymentResult<DailySupportResponse> =
        call { api.reportDailySupportNotReceived(paymentId) }

    private suspend fun <T> call(request: suspend () -> Response<T>): SupportPaymentResult<T> {
        return try {
            val response = request()
            val body = response.body()
            if (response.isSuccessful && body != null) SupportPaymentResult.Success(body)
            else SupportPaymentResult.Error(ApiErrors.message(response.errorBody()?.string()), response.code())
        } catch (e: Exception) {
            SupportPaymentResult.Error(networkMessage(e))
        }
    }

    private fun networkMessage(e: Exception): String = when {
        e is java.net.SocketTimeoutException -> "انتهت مهلة الاتصال بالخادم"
        e.message?.contains("Unable to resolve host") == true ||
            e.message?.contains("Failed to connect") == true -> "تعذّر الاتصال بالخادم"
        else -> e.localizedMessage ?: "خطأ في الشبكة"
    }
}

/** The text on a «دفعات الدعم» card. */
object SupportPaymentFormat {
    /** «الأسبوع ٣ · ٥ – ١١ ديسمبر». */
    fun weekLine(p: SupportPaymentResponse): String =
        "الأسبوع ${p.weekNumber.toArabic()} · ${formatArabicDayRange(p.weekStart, p.weekEnd)}"

    /** The server's «٨٠ ₪»; worked out from agorot if it is missing. */
    fun amount(p: SupportPaymentResponse): String =
        p.amountDisplay?.takeIf { it.isNotBlank() }?.toArabicNumerals()
            ?: run {
                val shekels = p.amount / 100
                val agorot = p.amount % 100
                val number = if (agorot == 0L) "$shekels" else "$shekels.${"%02d".format(agorot)}"
                "${number.toArabicNumerals()} ₪"
            }

    fun reference(p: SupportPaymentResponse): String? =
        p.reference?.takeIf { it.isNotBlank() }?.let { "رقم المرجع: $it" }

    fun status(p: SupportPaymentResponse): String =
        p.statusDisplay?.takeIf { it.isNotBlank() } ?: when (p.status) {
            "PENDING" -> "بانتظار تأكيدك"
            "CONFIRMED" -> "أكّدت الاستلام"
            "NOT_RECEIVED" -> "قلت إنك لم تستلمها"
            else -> p.status
        }
}

/** One row of «دفعات الدعم»: a weekly institution payment or a day of support from the Wathb fund. */
sealed interface SupportItem {
    /** Unique across both kinds (their ids may coincide). */
    val key: String

    data class Weekly(val payment: SupportPaymentResponse) : SupportItem {
        override val key: String get() = "weekly:${payment.id}"
    }

    data class Daily(val day: DailySupportResponse) : SupportItem {
        override val key: String get() = "daily:${day.id}"
    }
}

/** Both lists in one, newest first: weekly by when it was recorded, daily by when it was paid (or its date). */
object SupportList {
    private val GAZA: ZoneId = ZoneId.of("Asia/Gaza")

    fun merge(weekly: List<SupportPaymentResponse>, daily: List<DailySupportResponse>): List<SupportItem> =
        (weekly.map { SupportItem.Weekly(it) } + daily.map { SupportItem.Daily(it) })
            .sortedWith(compareByDescending<SupportItem> { sortTime(it) }.thenBy { it.key })

    fun sortTime(item: SupportItem): Instant = when (item) {
        is SupportItem.Weekly -> instant(item.payment.recordedAt) ?: instant(item.payment.weekEnd) ?: Instant.EPOCH
        is SupportItem.Daily -> instant(item.day.paidAt) ?: instant(item.day.date) ?: Instant.EPOCH
    }

    /** An ISO datetime with offset ("…Z", "…+02:00"), or a date ("YYYY-MM-DD", the start of that day in Gaza). */
    fun instant(iso: String?): Instant? {
        if (iso.isNullOrBlank()) return null
        return runCatching { OffsetDateTime.parse(iso).toInstant() }.getOrNull()
            ?: runCatching { LocalDate.parse(iso.take(10)).atStartOfDay(GAZA).toInstant() }.getOrNull()
    }

    /** Puts the server's updated row in place of the old one. */
    fun replace(items: List<SupportItem>, updated: SupportItem): List<SupportItem> =
        items.map { if (it.key == updated.key) updated else it }
}

/** The text on a daily support card. */
object DailySupportFormat {
    const val TITLE = "دعم يومي من صندوق وَثْب"

    /** Who pays, as the server says; the fund when an older server does not say. */
    fun title(d: DailySupportResponse): String = d.sourceDisplay?.takeIf { it.isNotBlank() } ?: TITLE

    /** «١٦ أكتوبر ٢٠٢٦». */
    fun date(d: DailySupportResponse): String = formatArabicDate(d.date)

    /** «عامل واحد», «عاملان», «٣ عمال», «١١ عاملًا». */
    fun workers(n: Int): String = when {
        n == 1 -> "عامل واحد"
        n == 2 -> "عاملان"
        n % 100 in 3..10 -> "${n.toArabic()} عمال"
        else -> "${n.toArabic()} عاملًا"
    }

    fun amount(d: DailySupportResponse): String =
        d.amountDisplay?.takeIf { it.isNotBlank() }?.toArabicNumerals() ?: shekels(d.amount)

    fun reference(d: DailySupportResponse): String? =
        d.reference?.takeIf { it.isNotBlank() }?.let { "رقم المرجع: $it" }

    fun state(d: DailySupportResponse): String =
        d.stateDisplay?.takeIf { it.isNotBlank() } ?: when (d.state) {
            "PAID" -> "صُرفت"
            "READY" -> "جاهزة للصرف"
            "WAITING" -> "بانتظار تأكيد العمال"
            "HELD" -> "موقوفة للمراجعة"
            "CLOSED" -> "أُغلقت بلا دعم"
            else -> d.state
        }

    /** The business's answer to a paid day; null before it is paid. */
    fun status(d: DailySupportResponse): String? =
        d.statusDisplay?.takeIf { it.isNotBlank() } ?: when (d.status) {
            "PENDING" -> "بانتظار تأكيدك"
            "CONFIRMED" -> "أكّدت الاستلام"
            "NOT_RECEIVED" -> "قلت إنها لم تصلك"
            else -> null
        }

    private fun shekels(agorot: Long): String {
        val number = if (agorot % 100 == 0L) "${agorot / 100}" else "${agorot / 100}.${"%02d".format(agorot % 100)}"
        return "${number.toArabicNumerals()} ₪"
    }
}
