package com.yawmiyati.app.data.programmes

import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.ApiErrors
import com.yawmiyati.app.data.api.ProgrammesApi
import com.yawmiyati.app.data.api.SupportPaymentResponse
import com.yawmiyati.app.ui.utils.formatArabicDayRange
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicNumerals
import retrofit2.Response

sealed class SupportPaymentResult<out T> {
    data class Success<T>(val data: T) : SupportPaymentResult<T>()
    /** [code] is the HTTP status (409 already answered, 404 not found), 0 for a network failure. */
    data class Error(val message: String, val code: Int = 0) : SupportPaymentResult<Nothing>()
}

/** «دفعات الدعم»: what an institution recorded, and the business's answer. */
class SupportPaymentRepository(private val api: ProgrammesApi = ApiClient.programmesApi) {

    suspend fun list(): SupportPaymentResult<List<SupportPaymentResponse>> = call { api.listSupportPayments() }

    suspend fun confirm(id: String): SupportPaymentResult<SupportPaymentResponse> =
        call { api.confirmSupportPayment(id) }

    suspend fun notReceived(id: String): SupportPaymentResult<SupportPaymentResponse> =
        call { api.reportSupportPaymentNotReceived(id) }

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
