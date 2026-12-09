package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.programmes.SupportItem
import com.yawmiyati.app.data.programmes.SupportList
import com.yawmiyati.app.data.programmes.SupportPaymentRepository
import com.yawmiyati.app.data.programmes.SupportPaymentResult
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

sealed class SupportPaymentsUiState {
    object Loading : SupportPaymentsUiState()
    object Empty : SupportPaymentsUiState()
    /** Weekly and daily rows together, newest first. */
    data class Success(val items: List<SupportItem>) : SupportPaymentsUiState()
    data class Error(val message: String) : SupportPaymentsUiState()
}

enum class SupportPaymentAnswer { CONFIRMED, NOT_RECEIVED }

sealed interface SupportPaymentActionState {
    object Idle : SupportPaymentActionState
    /** [itemKey] is [SupportItem.key]. */
    data class Loading(val itemKey: String, val answer: SupportPaymentAnswer) : SupportPaymentActionState
    data class Done(val answer: SupportPaymentAnswer) : SupportPaymentActionState
    data class Error(val message: String) : SupportPaymentActionState
}

/**
 * «حسابي ← دفعات الدعم» for a business: weekly payments an institution recorded and daily support
 * from the Wathb fund, newest first; confirm or deny each one that awaits an answer.
 */
class SupportPaymentsViewModel(
    private val repository: SupportPaymentRepository = SupportPaymentRepository()
) : ViewModel() {

    private val _uiState = MutableStateFlow<SupportPaymentsUiState>(SupportPaymentsUiState.Loading)
    val uiState: StateFlow<SupportPaymentsUiState> = _uiState

    private val _actionState = MutableStateFlow<SupportPaymentActionState>(SupportPaymentActionState.Idle)
    val actionState: StateFlow<SupportPaymentActionState> = _actionState

    init { load() }

    fun load() {
        viewModelScope.launch {
            _uiState.value = SupportPaymentsUiState.Loading
            _uiState.value = fetch()
        }
    }

    /**
     * Both lists at once. The weekly list decides success; the daily list is added when it loads
     * (an older server answers 404 and the screen shows the weekly payments alone).
     */
    private suspend fun fetch(): SupportPaymentsUiState {
        val weeklyCall = viewModelScope.async { repository.list() }
        val dailyCall = viewModelScope.async { repository.listDaily() }
        val weekly = weeklyCall.await()
        val daily = (dailyCall.await() as? SupportPaymentResult.Success)?.data.orEmpty()
        return when (weekly) {
            is SupportPaymentResult.Error -> SupportPaymentsUiState.Error(weekly.message)
            is SupportPaymentResult.Success -> {
                val items = SupportList.merge(weekly.data, daily)
                if (items.isEmpty()) SupportPaymentsUiState.Empty else SupportPaymentsUiState.Success(items)
            }
        }
    }

    fun confirm(item: SupportItem) = answer(item, SupportPaymentAnswer.CONFIRMED)

    fun reportNotReceived(item: SupportItem) = answer(item, SupportPaymentAnswer.NOT_RECEIVED)

    private fun answer(item: SupportItem, answer: SupportPaymentAnswer) {
        if (_actionState.value is SupportPaymentActionState.Loading) return
        val received = answer == SupportPaymentAnswer.CONFIRMED
        val request: suspend () -> SupportPaymentResult<SupportItem> = when (item) {
            is SupportItem.Weekly -> {
                val id = item.payment.id
                suspend {
                    when (val r = if (received) repository.confirm(id) else repository.notReceived(id)) {
                        is SupportPaymentResult.Success -> SupportPaymentResult.Success(SupportItem.Weekly(r.data))
                        is SupportPaymentResult.Error -> r
                    }
                }
            }
            is SupportItem.Daily -> {
                val paymentId = item.day.paymentId ?: return
                suspend {
                    when (val r = if (received) repository.confirmDaily(paymentId) else repository.dailyNotReceived(paymentId)) {
                        is SupportPaymentResult.Success -> SupportPaymentResult.Success(SupportItem.Daily(r.data))
                        is SupportPaymentResult.Error -> r
                    }
                }
            }
        }
        _actionState.value = SupportPaymentActionState.Loading(item.key, answer)
        viewModelScope.launch {
            _actionState.value = when (val r = request()) {
                is SupportPaymentResult.Success -> {
                    replace(r.data)
                    SupportPaymentActionState.Done(answer)
                }
                is SupportPaymentResult.Error -> {
                    // Already answered (e.g. on another device) or gone: show the server's current list.
                    if (r.code == 409 || r.code == 404) refreshQuietly()
                    SupportPaymentActionState.Error(r.message)
                }
            }
        }
    }

    private fun replace(updated: SupportItem) {
        val current = (_uiState.value as? SupportPaymentsUiState.Success)?.items ?: return
        _uiState.value = SupportPaymentsUiState.Success(SupportList.replace(current, updated))
    }

    private fun refreshQuietly() {
        viewModelScope.launch {
            val state = fetch()
            if (state !is SupportPaymentsUiState.Error) _uiState.value = state
        }
    }

    fun resetActionState() { _actionState.value = SupportPaymentActionState.Idle }
}
