package com.yawmiyati.app.data.placements

import com.google.gson.Gson
import com.google.gson.JsonObject
import com.yawmiyati.app.data.api.AbsenceResponse
import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.ApiErrors
import com.yawmiyati.app.data.api.ConfirmPeriodRequest
import com.yawmiyati.app.data.api.ConsentBody
import com.yawmiyati.app.data.api.DeclarePeriodRequest
import com.yawmiyati.app.data.api.ExcuseRequest
import com.yawmiyati.app.data.api.ExtensionRequestBody
import com.yawmiyati.app.data.api.ExtensionRequestResponse
import com.yawmiyati.app.data.api.PeriodPayResponse
import com.yawmiyati.app.data.api.PlacementApplicationResponse
import com.yawmiyati.app.data.api.PlacementCreateRequest
import com.yawmiyati.app.data.api.PlacementResponse
import com.yawmiyati.app.data.api.PlacementsApi
import com.yawmiyati.app.data.api.QualificationResponse
import com.yawmiyati.app.data.api.QualificationUpdateRequest
import com.yawmiyati.app.data.api.ReasonRequest
import com.yawmiyati.app.data.api.ReportPeriodRequest
import com.yawmiyati.app.data.api.SeatAbsencesResponse
import com.yawmiyati.app.data.api.SeatDaysResponse
import com.yawmiyati.app.data.api.SeatResponse
import com.yawmiyati.app.data.api.SettlePeriodRequest
import com.yawmiyati.app.data.api.TerminationRequestResponse
import retrofit2.Response

sealed class PlacementResult<out T> {
    data class Success<T>(val data: T) : PlacementResult<T>()
    /** [code]: the server's short error code (`placement_period`, `below_threshold`, …) when it sent one. */
    data class Error(val message: String, val code: String? = null, val status: Int? = null) : PlacementResult<Nothing>() {
        val isAuth: Boolean get() = status == 401
        val notFound: Boolean get() = status == 404
    }
}

/** The server's errors that the screens word themselves (never a raw error). */
object PlacementErrors {
    const val PLACEMENT_PERIOD = "placement_period"
    /** A day of a placement is confirmed, paid and reported by period, from the seat's screen. */
    const val PERIOD_ONLY = "هذا يوم من فرصة عمل ممتدة: أجره يُدفع ويُؤكَّد عن الفترة كلها من صفحة المقعد، لا يومًا بيوم."

    /** The code the server sent in {"error": …}, or null. */
    fun code(body: String?): String? = runCatching {
        Gson().fromJson(body, JsonObject::class.java)?.get("error")?.takeIf { !it.isJsonNull }?.asString
    }.getOrNull()

    fun message(body: String?): String = if (code(body) == PLACEMENT_PERIOD) PERIOD_ONLY else ApiErrors.message(body)
}

/** Every call of «فرص العمل الممتدة»; the view models own the states. */
open class PlacementsRepository(private val api: PlacementsApi = ApiClient.placementsApi) {

    open suspend fun listPlacements(programme: Int? = null) = call { api.listPlacements(programme) }
    open suspend fun getPlacement(id: Int) = call { api.getPlacement(id) }
    open suspend fun createPlacement(request: PlacementCreateRequest) = call { api.createPlacement(request) }
    open suspend fun publishPlacement(id: Int) = call { api.publishPlacement(id) }
    open suspend fun cancelPlacement(id: Int, reason: String) = call { api.cancelPlacement(id, ReasonRequest(reason)) }
    open suspend fun apply(id: Int, coverNote: String = ""): PlacementResult<PlacementApplicationResponse> =
        call { api.apply(id, mapOf("cover_note" to coverNote)) }
    open suspend fun applications(id: Int) = call { api.applications(id) }
    open suspend fun offer(id: Int, app: Int) = call { api.offer(id, app) }
    open suspend fun reject(id: Int, app: Int) = call { api.reject(id, app) }
    open suspend fun withdrawApplication(id: Int, app: Int) = call { api.withdrawApplication(id, app) }
    open suspend fun placementSeats(id: Int) = call { api.placementSeats(id) }

    open suspend fun listSeats(): PlacementResult<List<SeatResponse>> = call { api.listSeats() }
    open suspend fun getSeat(id: Int): PlacementResult<SeatResponse> = call { api.getSeat(id) }
    open suspend fun seatDays(id: Int): PlacementResult<SeatDaysResponse> = call { api.seatDays(id) }
    open suspend fun acceptSeat(id: Int): PlacementResult<SeatResponse> = call { api.acceptSeat(id) }
    open suspend fun declineSeat(id: Int) = call { api.declineSeat(id) }
    open suspend fun withdrawSeat(id: Int, reason: String): PlacementResult<SeatResponse> = call { api.withdrawSeat(id, ReasonRequest(reason)) }
    open suspend fun seatAbsences(id: Int): PlacementResult<SeatAbsencesResponse> = call { api.seatAbsences(id) }
    open suspend fun excuse(absenceId: Int, kind: String, note: String): PlacementResult<AbsenceResponse> =
        call { api.excuse(absenceId, ExcuseRequest(kind, note)) }
    open suspend fun requestTermination(seatId: Int, reason: String): PlacementResult<TerminationRequestResponse> =
        call { api.requestTermination(seatId, ReasonRequest(reason)) }

    open suspend fun periodPays(seat: Int? = null): PlacementResult<List<PeriodPayResponse>> = call { api.periodPays(seat) }
    open suspend fun periodPay(id: Int): PlacementResult<PeriodPayResponse> = call { api.periodPay(id) }
    open suspend fun declarePeriod(id: Int, reference: String): PlacementResult<PeriodPayResponse> =
        call { api.declarePeriod(id, DeclarePeriodRequest(reference.trim())) }
    /** [password] only when the phone could not run BiometricPrompt (as the per-day acknowledgement). */
    open suspend fun confirmPeriod(id: Int, password: String? = null): PlacementResult<PeriodPayResponse> =
        call { api.confirmPeriod(id, ConfirmPeriodRequest(password)) }
    open suspend fun reportPeriod(id: Int, category: String, description: String): PlacementResult<PeriodPayResponse> =
        call { api.reportPeriod(id, ReportPeriodRequest(category, description.trim())) }
    open suspend fun settlePeriod(id: Int, action: String, notes: String): PlacementResult<PeriodPayResponse> =
        call { api.settlePeriod(id, SettlePeriodRequest(action, notes.trim())) }
    open suspend fun requestExtension(id: Int, reasonKind: String, until: String, note: String): PlacementResult<ExtensionRequestResponse> =
        call { api.requestExtension(id, ExtensionRequestBody(reasonKind, until, note.trim())) }

    open suspend fun qualification(): PlacementResult<QualificationResponse> = call { api.qualification() }
    open suspend fun updateQualification(request: QualificationUpdateRequest) = call { api.updateQualification(request) }
    open suspend fun consent(kind: String, given: Boolean) = call { api.consent(ConsentBody(kind, given)) }

    private suspend fun <T> call(block: suspend () -> Response<T>): PlacementResult<T> = try {
        val response = block()
        val body = response.body()
        if (response.isSuccessful && body != null) PlacementResult.Success(body)
        else {
            val raw = response.errorBody()?.string()
            PlacementResult.Error(PlacementErrors.message(raw), PlacementErrors.code(raw), response.code())
        }
    } catch (e: Exception) {
        PlacementResult.Error(networkMessage(e))
    }

    private fun networkMessage(e: Exception): String = when {
        e is java.net.SocketTimeoutException -> "انتهت مهلة الاتصال بالخادم"
        e.message?.contains("Unable to resolve host") == true || e.message?.contains("Failed to connect") == true ->
            "تعذّر الاتصال بالخادم"
        else -> e.localizedMessage ?: "خطأ في الشبكة"
    }
}
