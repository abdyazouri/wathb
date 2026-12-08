package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.api.SupportPaymentResponse
import com.yawmiyati.app.data.programmes.SupportPaymentRepository
import com.yawmiyati.app.data.programmes.SupportPaymentResult
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

sealed class SupportPaymentsUiState {
    object Loading : SupportPaymentsUiState()
    object Empty : SupportPaymentsUiState()
    data class Success(val payments: List<SupportPaymentResponse>) : SupportPaymentsUiState()
    data class Error(val message: String) : SupportPaymentsUiState()
}

enum class SupportPaymentAnswer { CONFIRMED, NOT_RECEIVED }

sealed interface SupportPaymentActionState {
    object Idle : SupportPaymentActionState
    data class Loading(val paymentId: String, val answer: SupportPaymentAnswer) : SupportPaymentActionState
    data class Done(val answer: SupportPaymentAnswer) : SupportPaymentActionState
    data class Error(val message: String) : SupportPaymentActionState
}

/** «حسابي ← دفعات الدعم» for a business: confirm or deny each payment an institution recorded. */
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
            _uiState.value = when (val r = repository.list()) {
                is SupportPaymentResult.Success ->
                    if (r.data.isEmpty()) SupportPaymentsUiState.Empty else SupportPaymentsUiState.Success(r.data)
                is SupportPaymentResult.Error -> SupportPaymentsUiState.Error(r.message)
            }
        }
    }

    fun confirm(paymentId: String) = answer(paymentId, SupportPaymentAnswer.CONFIRMED)

    fun reportNotReceived(paymentId: String) = answer(paymentId, SupportPaymentAnswer.NOT_RECEIVED)

    private fun answer(paymentId: String, answer: SupportPaymentAnswer) {
        if (_actionState.value is SupportPaymentActionState.Loading) return
        _actionState.value = SupportPaymentActionState.Loading(paymentId, answer)
        viewModelScope.launch {
            val r = when (answer) {
                SupportPaymentAnswer.CONFIRMED -> repository.confirm(paymentId)
                SupportPaymentAnswer.NOT_RECEIVED -> repository.notReceived(paymentId)
            }
            _actionState.value = when (r) {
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

    private fun replace(updated: SupportPaymentResponse) {
        val current = (_uiState.value as? SupportPaymentsUiState.Success)?.payments ?: return
        _uiState.value = SupportPaymentsUiState.Success(current.map { if (it.id == updated.id) updated else it })
    }

    private fun refreshQuietly() {
        viewModelScope.launch {
            when (val r = repository.list()) {
                is SupportPaymentResult.Success ->
                    _uiState.value = if (r.data.isEmpty()) SupportPaymentsUiState.Empty else SupportPaymentsUiState.Success(r.data)
                is SupportPaymentResult.Error -> {}
            }
        }
    }

    fun resetActionState() { _actionState.value = SupportPaymentActionState.Idle }
}
