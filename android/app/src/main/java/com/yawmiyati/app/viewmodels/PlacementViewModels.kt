package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.api.PeriodPayResponse
import com.yawmiyati.app.data.api.PlacementApplicationResponse
import com.yawmiyati.app.data.api.PlacementCreateRequest
import com.yawmiyati.app.data.api.PlacementResponse
import com.yawmiyati.app.data.api.QualificationResponse
import com.yawmiyati.app.data.api.QualificationUpdateRequest
import com.yawmiyati.app.data.api.SeatAbsencesResponse
import com.yawmiyati.app.data.api.SeatDayResponse
import com.yawmiyati.app.data.api.SeatResponse
import com.yawmiyati.app.data.auth.SessionEventBus
import com.yawmiyati.app.data.placements.PlacementResult
import com.yawmiyati.app.data.placements.PlacementsGate
import com.yawmiyati.app.data.placements.PlacementsRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

/** One action at a time; the screen shows the message and resets. */
sealed class PlacementAction {
    object Idle : PlacementAction()
    object Loading : PlacementAction()
    data class Done(val message: String) : PlacementAction()
    data class Error(val message: String, val code: String? = null) : PlacementAction()
}

/** Shared by the view models below: run one call, publish its outcome, reload. */
abstract class PlacementActionViewModel : ViewModel() {
    protected val actionFlow = MutableStateFlow<PlacementAction>(PlacementAction.Idle)
    val action: StateFlow<PlacementAction> = actionFlow

    fun resetAction() { actionFlow.value = PlacementAction.Idle }

    protected fun perform(success: String, reload: suspend () -> Unit = {}, block: suspend () -> PlacementResult<*>) {
        if (actionFlow.value is PlacementAction.Loading) return
        viewModelScope.launch {
            actionFlow.value = PlacementAction.Loading
            actionFlow.value = when (val r = block()) {
                is PlacementResult.Success -> { reload(); PlacementAction.Done(success) }
                is PlacementResult.Error -> {
                    if (r.isAuth) SessionEventBus.emitSessionExpired()
                    PlacementAction.Error(r.message, r.code)
                }
            }
        }
    }
}

// ── the worker: the list, one placement, the seat ─────────────────────────────

data class WorkerPlacementsState(
    val loading: Boolean = true,
    val placements: List<PlacementResponse> = emptyList(),
    val seats: List<SeatResponse> = emptyList(),
    val error: String? = null,
)

class WorkerPlacementsViewModel(private val repository: PlacementsRepository = PlacementsRepository()) : PlacementActionViewModel() {
    private val _state = MutableStateFlow(WorkerPlacementsState())
    val state: StateFlow<WorkerPlacementsState> = _state

    fun load() {
        viewModelScope.launch {
            val placements = repository.listPlacements()
            val seats = repository.listSeats()
            _state.value = WorkerPlacementsState(
                loading = false,
                placements = (placements as? PlacementResult.Success)?.data.orEmpty(),
                seats = (seats as? PlacementResult.Success)?.data.orEmpty(),
                error = (placements as? PlacementResult.Error)?.message,
            )
            PlacementsGate.set(_state.value.placements.isNotEmpty() || _state.value.seats.isNotEmpty())
        }
    }

    fun apply(placementId: Int, coverNote: String) =
        perform("أُرسل طلبك لفرصة العمل الممتدة", reload = { load() }) { repository.apply(placementId, coverNote) }

    fun withdrawApplication(placement: PlacementResponse) {
        val app = placement.myApplication ?: return
        perform("سُحب طلبك", reload = { load() }) { repository.withdrawApplication(placement.id, app.id) }
    }

    fun acceptSeat(seatId: Int) = perform("قبلت المقعد. تظهر أيام عملك يومًا بيوم في «مهامي».", reload = { load() }) { repository.acceptSeat(seatId) }
    fun declineSeat(seatId: Int) = perform("رفضت العرض", reload = { load() }) { repository.declineSeat(seatId) }
}

data class SeatState(
    val loading: Boolean = true,
    val seat: SeatResponse? = null,
    val days: List<SeatDayResponse> = emptyList(),
    val absences: SeatAbsencesResponse? = null,
    val periodPays: List<PeriodPayResponse> = emptyList(),
    val error: String? = null,
)

/** «مقعدي»: the calendar of days, the absences and their excuses, the period pays, the withdrawal. */
class SeatViewModel(private val repository: PlacementsRepository = PlacementsRepository()) : PlacementActionViewModel() {
    private val _state = MutableStateFlow(SeatState())
    val state: StateFlow<SeatState> = _state

    fun load(seatId: Int) {
        viewModelScope.launch {
            val seat = repository.getSeat(seatId)
            if (seat is PlacementResult.Error) {
                if (seat.isAuth) SessionEventBus.emitSessionExpired()
                _state.value = SeatState(loading = false, error = seat.message)
                return@launch
            }
            val data = (seat as PlacementResult.Success).data
            val absences = (repository.seatAbsences(seatId) as? PlacementResult.Success)?.data
            val pays = (repository.periodPays(seatId) as? PlacementResult.Success)?.data.orEmpty()
            _state.value = SeatState(loading = false, seat = data, days = data.days.orEmpty(), absences = absences, periodPays = pays)
        }
    }

    fun acceptSeat(seatId: Int) = perform("قبلت المقعد", reload = { load(seatId) }) { repository.acceptSeat(seatId) }
    fun declineSeat(seatId: Int) = perform("رفضت العرض", reload = { load(seatId) }) { repository.declineSeat(seatId) }
    fun withdraw(seatId: Int, reason: String) = perform("سُجِّل انسحابك", reload = { load(seatId) }) { repository.withdrawSeat(seatId, reason) }
    fun excuse(seatId: Int, absenceId: Int, kind: String, note: String) =
        perform("أُضيف العذر", reload = { load(seatId) }) { repository.excuse(absenceId, kind, note) }

    /** Call only after the worker passed BiometricPrompt, or with their [password] (one confirmation for the period). */
    /** No snackbar on success: the period card itself says «أُكّد استلام أجر هذه الفترة», and a bar would cover «الانسحاب من المقعد». */
    fun confirmPeriod(seatId: Int, periodPayId: Int, password: String? = null) =
        perform("", reload = { load(seatId) }) { repository.confirmPeriod(periodPayId, password) }

    fun reportPeriod(seatId: Int, periodPayId: Int, category: String, description: String) =
        perform("أُرسل بلاغك، ويحسمه مشرف وَثْب", reload = { load(seatId) }) { repository.reportPeriod(periodPayId, category, description) }

    // host-side actions on the same seat screen
    fun requestTermination(seatId: Int, reason: String) =
        perform("أُرسل طلب الإنهاء إلى المؤسسة", reload = { load(seatId) }) { repository.requestTermination(seatId, reason) }
    fun requestExtension(seatId: Int, periodPayId: Int, reasonKind: String, until: String, note: String) =
        perform("أُرسل طلب التمديد", reload = { load(seatId) }) { repository.requestExtension(periodPayId, reasonKind, until, note) }
}

// ── the host ─────────────────────────────────────────────────────────────────

data class HostPlacementsState(
    val loading: Boolean = true,
    val placements: List<PlacementResponse> = emptyList(),
    val error: String? = null,
)

class HostPlacementsViewModel(private val repository: PlacementsRepository = PlacementsRepository()) : PlacementActionViewModel() {
    private val _state = MutableStateFlow(HostPlacementsState())
    val state: StateFlow<HostPlacementsState> = _state
    private val _created = MutableStateFlow<PlacementResponse?>(null)
    /** The draft just created: the screen goes to it. */
    val created: StateFlow<PlacementResponse?> = _created

    fun load() {
        viewModelScope.launch {
            _state.value = when (val r = repository.listPlacements()) {
                is PlacementResult.Success -> HostPlacementsState(loading = false, placements = r.data)
                is PlacementResult.Error -> { if (r.isAuth) SessionEventBus.emitSessionExpired(); HostPlacementsState(loading = false, error = r.message) }
            }
        }
    }

    fun create(request: PlacementCreateRequest) = perform("حُفظت المسودة", reload = { load() }) {
        repository.createPlacement(request).also { if (it is PlacementResult.Success) _created.value = it.data }
    }

    fun createdShown() { _created.value = null }
}

data class HostPlacementState(
    val loading: Boolean = true,
    val placement: PlacementResponse? = null,
    val applications: List<PlacementApplicationResponse> = emptyList(),
    val seats: List<SeatResponse> = emptyList(),
    val error: String? = null,
)

/** One placement as its host sees it: terms, applicants (offer, reject), seats. */
class HostPlacementViewModel(private val repository: PlacementsRepository = PlacementsRepository()) : PlacementActionViewModel() {
    private val _state = MutableStateFlow(HostPlacementState())
    val state: StateFlow<HostPlacementState> = _state

    fun load(id: Int) {
        viewModelScope.launch {
            val placement = repository.getPlacement(id)
            if (placement is PlacementResult.Error) {
                if (placement.isAuth) SessionEventBus.emitSessionExpired()
                _state.value = HostPlacementState(loading = false, error = placement.message)
                return@launch
            }
            val applications = (repository.applications(id) as? PlacementResult.Success)?.data.orEmpty()
            val seats = (repository.placementSeats(id) as? PlacementResult.Success)?.data.orEmpty()
            _state.value = HostPlacementState(false, (placement as PlacementResult.Success).data, applications, seats)
        }
    }

    fun publish(id: Int) = perform("نُشرت فرصة العمل الممتدة", reload = { load(id) }) { repository.publishPlacement(id) }
    fun cancel(id: Int, reason: String) = perform("أُلغيت", reload = { load(id) }) { repository.cancelPlacement(id, reason) }
    fun offer(id: Int, app: Int) = perform("عُرض المقعد على العامل", reload = { load(id) }) { repository.offer(id, app) }
    fun reject(id: Int, app: Int) = perform("رُفض الطلب", reload = { load(id) }) { repository.reject(id, app) }
}

data class PeriodPayState(val loading: Boolean = true, val pay: PeriodPayResponse? = null, val error: String? = null)

/** «أجر الفترة» for the host: the amount, the days behind it, one transfer with one transaction number. */
class PeriodPayViewModel(private val repository: PlacementsRepository = PlacementsRepository()) : PlacementActionViewModel() {
    private val _state = MutableStateFlow(PeriodPayState())
    val state: StateFlow<PeriodPayState> = _state

    fun load(id: Int) {
        viewModelScope.launch {
            _state.value = when (val r = repository.periodPay(id)) {
                is PlacementResult.Success -> PeriodPayState(false, r.data)
                is PlacementResult.Error -> { if (r.isAuth) SessionEventBus.emitSessionExpired(); PeriodPayState(false, error = r.message) }
            }
        }
    }

    fun declare(id: Int, reference: String) =
        perform("سُجِّل الدفع. يصل العامل إشعار ليؤكد الاستلام مرة واحدة.", reload = { load(id) }) { repository.declarePeriod(id, reference) }
    fun requestExtension(id: Int, reasonKind: String, until: String, note: String) =
        perform("أُرسل طلب التمديد", reload = { load(id) }) { repository.requestExtension(id, reasonKind, until, note) }
    fun settle(id: Int, action: String, notes: String) =
        perform("تم تحديث النزاع بنجاح", reload = { load(id) }) { repository.settlePeriod(id, action, notes) }
}

// ── the admin: placement wages and disputes in the existing lists ────────────

/** The host's period pays across its seats, for «الأجور»: the ones to transfer first. */
class HostPeriodPaysViewModel(private val repository: PlacementsRepository = PlacementsRepository()) : ViewModel() {
    private val _pays = MutableStateFlow<List<PeriodPayResponse>>(emptyList())
    val pays: StateFlow<List<PeriodPayResponse>> = _pays

    fun load() {
        viewModelScope.launch {
            (repository.periodPays() as? PlacementResult.Success)?.let { r ->
                _pays.value = r.data.sortedWith(compareBy({ !it.payable }, { it.effectiveDueDate }))
            }
        }
    }
}

/** Which wages and disputes belong to a period pay, so the admin's lists mark them and settle by period. */
data class PeriodMarks(val wageToPay: Map<String, PeriodPayResponse> = emptyMap()) {
    fun payOf(wageId: String?): PeriodPayResponse? = wageId?.let { wageToPay[it] }
}

class AdminPeriodPaysViewModel(private val repository: PlacementsRepository = PlacementsRepository()) : PlacementActionViewModel() {
    private val _marks = MutableStateFlow(PeriodMarks())
    val marks: StateFlow<PeriodMarks> = _marks

    /** Nothing while the server's placements are off (no call is made). */
    fun load() {
        if (!PlacementsGate.enabled()) { _marks.value = PeriodMarks(); return }
        viewModelScope.launch {
            val pays = (repository.periodPays() as? PlacementResult.Success)?.data.orEmpty()
                .filter { it.status in listOf("AWAITING_ACK", "DISPUTED", "DECLARED") }
            val map = mutableMapOf<String, PeriodPayResponse>()
            for (pay in pays) {
                val detail = (repository.periodPay(pay.id) as? PlacementResult.Success)?.data ?: continue
                detail.days?.forEach { day -> day.wageId?.let { map[it] = detail } }
            }
            _marks.value = PeriodMarks(map)
        }
    }

    fun settle(payId: Int, action: String, notes: String) =
        perform("تم تحديث النزاع بنجاح", reload = { load() }) { repository.settlePeriod(payId, action, notes) }
}

// ── the worker's qualification ──────────────────────────────────────────────

data class QualificationState(val loading: Boolean = true, val qualification: QualificationResponse? = null, val error: String? = null)

class QualificationViewModel(private val repository: PlacementsRepository = PlacementsRepository()) : PlacementActionViewModel() {
    private val _state = MutableStateFlow(QualificationState())
    val state: StateFlow<QualificationState> = _state

    fun load() {
        viewModelScope.launch {
            _state.value = when (val r = repository.qualification()) {
                is PlacementResult.Success -> QualificationState(false, r.data)
                is PlacementResult.Error -> QualificationState(false, error = r.message)
            }
        }
    }

    fun save(request: QualificationUpdateRequest) = perform("حُفظ المؤهل", reload = { load() }) { repository.updateQualification(request) }
    fun consent(kind: String, given: Boolean) =
        perform(if (given) "سُجِّلت موافقتك" else "سُحبت موافقتك", reload = { load() }) { repository.consent(kind, given) }
}
