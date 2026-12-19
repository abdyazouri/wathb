package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.admin.AdminReserveRepository
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.ReserveAdmin
import com.yawmiyati.app.data.api.MoneyAccountRow
import com.yawmiyati.app.data.api.NamedRef
import com.yawmiyati.app.data.api.ReserveClaim
import com.yawmiyati.app.data.api.ReservePayout
import com.yawmiyati.app.data.api.ReserveReconciliation
import com.yawmiyati.app.data.api.ReserveRefundResponse
import com.yawmiyati.app.data.api.ReserveTopUp
import com.yawmiyati.app.data.api.ReserveTopUpRequest
import com.yawmiyati.app.data.api.ReserveTopUps
import com.yawmiyati.app.data.api.ReserveWeekRow
import com.yawmiyati.app.data.api.ServerAction
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

/** A screen's data: loading, loaded, or the error to show with «إعادة المحاولة». */
sealed interface Loadable<out T> {
    data object Loading : Loadable<Nothing>
    data class Ready<T>(val data: T) : Loadable<T>
    data class Failed(val message: String) : Loadable<Nothing>
}

/**
 * One screen of «الرصيد المحجوز» (as iOS): loaded each time the screen opens (ReserveScaffold); a load error replaces the screen only before anything was shown, then it is a
 * snackbar. An action from a dialog returns null on success (with its snackbar), or the error to show in the dialog.
 */
abstract class ReserveAdminViewModel<T>(protected val repository: AdminReserveRepository) : AdminLoadViewModel<T>()

/**
 * An admin screen's data and its snackbar (the «الرصيد المحجوز» and «المؤسسات والبرامج» screens): loaded each time the
 * screen opens; a load error replaces the screen only before anything was shown, then it is a snackbar.
 */
abstract class AdminLoadViewModel<T> : ViewModel() {
    protected val _state = MutableStateFlow<Loadable<T>>(Loadable.Loading)
    val state: StateFlow<Loadable<T>> = _state
    private val _message = MutableStateFlow<String?>(null)
    val message: StateFlow<String?> = _message

    protected abstract suspend fun fetch(): AdminResult<T>

    /** Whether a load error that comes after data was shown is a snackbar (iOS «الأسابيع» drops it). */
    protected open val toastsLateErrors = true

    fun load() {
        viewModelScope.launch { reload() }
    }

    protected suspend fun reload() {
        when (val r = fetch()) {
            is AdminResult.Success -> _state.value = Loadable.Ready(r.data)
            is AdminResult.Error ->
                if (_state.value !is Loadable.Ready) _state.value = Loadable.Failed(r.message)
                else if (toastsLateErrors) _message.value = r.message
        }
    }

    protected fun toast(text: String?) { if (!text.isNullOrBlank()) _message.value = text }
    fun messageShown() { _message.value = null }

    /** Runs [call]; on success [onSuccess] (which may toast and reload). Returns the error, or null. */
    protected suspend fun <R> perform(call: suspend () -> AdminResult<R>, onSuccess: suspend (R) -> Unit): String? =
        when (val r = call()) {
            is AdminResult.Success -> { onSuccess(r.data); null }
            is AdminResult.Error -> r.message
        }
}

/** «الأجور المستحقة»: «للتحويل» (not yet sent) or «حُوِّلت» (SENT). */
class ReservePayoutsViewModel(repository: AdminReserveRepository = AdminReserveRepository()) :
    ReserveAdminViewModel<List<ReservePayout>>(repository) {
    private val _sent = MutableStateFlow(false)
    val sent: StateFlow<Boolean> = _sent

    override suspend fun fetch() = repository.payouts(if (_sent.value) "SENT" else null)

    fun setSent(value: Boolean) {
        if (_sent.value == value) return
        _sent.value = value
        _state.value = Loadable.Loading
        load()
    }

    private fun replace(p: ReservePayout) {
        val rows = (_state.value as? Loadable.Ready)?.data ?: return
        val i = rows.indexOfFirst { it.id == p.id }
        if (i >= 0) _state.value = Loadable.Ready(rows.toMutableList().also { it[i] = p })
    }

    suspend fun markSent(p: ReservePayout, reference: String, fee: Long) =
        perform({ repository.payoutSent(p.id, reference, fee) }) { replace(it); toast("سُجّل التحويل، وأُبلغ العامل") }

    /** The rows on screen now (none while loading). */
    fun rows(): List<ReservePayout> = (_state.value as? Loadable.Ready)?.data.orEmpty()

    /** Sent through Jawwal Pay's transfer code from the dialer: the reference from its message is optional. */
    suspend fun markSentByCode(p: ReservePayout, reference: String) =
        perform({ repository.payoutSent(p.id, reference, 0, ReserveAdmin.USSD_VIA) }) {
            replace(it); toast("سُجّل التحويل، وأُبلغ العامل")
        }

    suspend fun markFailed(p: ReservePayout, reason: String) =
        perform({ repository.payoutFailed(p.id, reason) }) { toast("عاد الأجر إلى قائمة التحويل"); reload() }

    suspend fun decide(p: ReservePayout, choice: String, note: String) =
        perform({ repository.payoutDecide(p.id, choice, note) }) { replace(it); toast(ReserveAdmin.decisionToast(choice)) }

    /** A provider button the server offered (one payout, or all at once): the server's message, then the list again. */
    fun runAction(payout: ReservePayout?, action: ServerAction) {
        viewModelScope.launch {
            val r = if (payout != null) repository.payoutAction(payout.id, action.key)
                    else repository.payoutBatchAction(action.key)
            when (r) {
                is AdminResult.Success -> { toast(r.data.message); reload() }
                is AdminResult.Error -> toast(r.message)
            }
        }
    }
}

/** «تحويلات المنشآت»: the open «أعلمنا بتحويلك», the latest top-ups, and the pairs the form offers. */
class ReserveTopUpsViewModel(repository: AdminReserveRepository = AdminReserveRepository()) :
    ReserveAdminViewModel<ReserveTopUps>(repository) {
    private val _pairs = MutableStateFlow<List<Pair<NamedRef, NamedRef>>>(emptyList())
    val pairs: StateFlow<List<Pair<NamedRef, NamedRef>>> = _pairs

    override suspend fun fetch(): AdminResult<ReserveTopUps> {
        val r = repository.topUps()
        if (r is AdminResult.Success) {
            // The data shows; a failure reading the weeks is then a snackbar (as iOS).
            _state.value = Loadable.Ready(r.data)
            when (val w = repository.weeks()) {
                is AdminResult.Success -> _pairs.value = ReserveAdmin.topUpPairs(w.data)
                is AdminResult.Error -> toast(w.message)
            }
        }
        return r
    }

    suspend fun record(request: ReserveTopUpRequest) =
        perform({ repository.recordTopUp(request) }) { toast("سُجّل الوارد، وأُبلغت المنشأة"); reload() }

    suspend fun reject(c: ReserveClaim, note: String) = perform({ repository.rejectClaim(c.id, note) }) { reload() }

    suspend fun void(t: ReserveTopUp, reason: String) =
        perform({ repository.voidTopUp(t.id, reason) }) { toast("أُلغي التحويل"); reload() }
}

/** «الإعادات»: the refunds due, the earliest first. */
class ReserveRefundsViewModel(repository: AdminReserveRepository = AdminReserveRepository()) :
    ReserveAdminViewModel<List<ReserveRefundResponse>>(repository) {
    override suspend fun fetch() = repository.refunds()

    suspend fun markSent(r: ReserveRefundResponse, reference: String, fee: Long, destination: String?) =
        perform({ repository.refundSent(r.id, reference, fee, destination) }) {
            toast("سُجّلت الإعادة، وأُبلغت المنشأة"); reload()
        }

    suspend fun cancel(r: ReserveRefundResponse, reason: String) =
        perform({ repository.refundCancel(r.id, reason) }) { reload() }
}

/** «الأسابيع والمقاعد». */
class ReserveWeeksViewModel(repository: AdminReserveRepository = AdminReserveRepository()) :
    ReserveAdminViewModel<List<ReserveWeekRow>>(repository) {
    override val toastsLateErrors = false

    override suspend fun fetch() = repository.weeks()
}

/** «مطابقة الحسابات»: what the app holds, what is late, the count of every account, new accounts and funding. */
class ReserveCountViewModel(repository: AdminReserveRepository = AdminReserveRepository()) :
    ReserveAdminViewModel<ReserveReconciliation>(repository) {
    private val _busy = MutableStateFlow(false)
    val busy: StateFlow<Boolean> = _busy
    private val _saveError = MutableStateFlow<String?>(null)
    val saveError: StateFlow<String?> = _saveError
    /** Bumped after a count is saved, so the screen clears what was typed. */
    private val _saved = MutableStateFlow(0)
    val saved: StateFlow<Int> = _saved

    override suspend fun fetch() = repository.reconciliation()

    fun save(accounts: List<MoneyAccountRow>, typed: Map<Int, String>, note: String) {
        val balances = ReserveAdmin.countBalances(accounts, typed) ?: return
        if (_busy.value) return
        _busy.value = true
        viewModelScope.launch {
            try {
                when (val r = repository.recordCount(balances, note.trim())) {
                    is AdminResult.Success -> {
                        toast(ReserveAdmin.countToast(r.data))
                        _saveError.value = null
                        _saved.value += 1
                        reload()
                    }
                    is AdminResult.Error -> _saveError.value = r.message
                }
            } finally {
                _busy.value = false
            }
        }
    }

    suspend fun addAccount(kind: String, name: String) =
        perform({ repository.addMoneyAccount(name, kind, "") }) { reload() }

    /** «تمويل تشغيلي»: Wathb's money that covers the transfer fees. */
    suspend fun fund(reference: String, amount: Long): String? {
        if (amount <= 0) return ReserveAdmin.OPERATING_AMOUNT_ERROR
        return perform({ repository.recordOperating("FUNDING", amount, reference, "") }) { toast("سُجّل التمويل"); reload() }
    }
}
