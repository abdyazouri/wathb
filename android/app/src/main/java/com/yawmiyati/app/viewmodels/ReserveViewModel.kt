package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.api.ReserveSummaryResponse
import com.yawmiyati.app.data.api.ReserveTransferNotice
import com.yawmiyati.app.data.programmes.ReserveRepository
import com.yawmiyati.app.data.programmes.SupportPaymentResult
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

sealed interface ReserveUiState {
    data object Loading : ReserveUiState
    data class Success(val summary: ReserveSummaryResponse) : ReserveUiState
    data class Error(val message: String) : ReserveUiState
}

/** «الرصيد المحجوز»: the summary, «أعلمنا بتحويلك» and «أعيدوا رصيدي». */
class ReserveViewModel(private val repository: ReserveRepository = ReserveRepository()) : ViewModel() {
    private val _state = MutableStateFlow<ReserveUiState>(ReserveUiState.Loading)
    val state: StateFlow<ReserveUiState> = _state

    /** A message for the snackbar after an action (null when shown). */
    private val _message = MutableStateFlow<String?>(null)
    val message: StateFlow<String?> = _message

    private val _busy = MutableStateFlow(false)
    val busy: StateFlow<Boolean> = _busy

    init { load() }

    fun load() {
        viewModelScope.launch {
            when (val r = repository.summary()) {
                is SupportPaymentResult.Success -> _state.value = ReserveUiState.Success(r.data)
                is SupportPaymentResult.Error ->
                    if (_state.value !is ReserveUiState.Success) _state.value = ReserveUiState.Error(r.message)
                    else _message.value = r.message
            }
        }
    }

    fun notifyTransfer(notice: ReserveTransferNotice, onDone: () -> Unit) = act {
        when (val r = repository.notifyTransfer(notice)) {
            is SupportPaymentResult.Success -> {
                _message.value = (_state.value as? ReserveUiState.Success)?.summary?.text("notice_sent")
                onDone()
            }
            is SupportPaymentResult.Error -> _message.value = r.message
        }
    }

    fun requestRefund(programme: Int) = act {
        when (val r = repository.requestRefund(programme)) {
            is SupportPaymentResult.Success -> { _message.value = "سجّلنا طلب الإعادة."; load() }
            is SupportPaymentResult.Error -> _message.value = r.message
        }
    }

    fun messageShown() { _message.value = null }

    private fun act(block: suspend () -> Unit) {
        if (_busy.value) return
        _busy.value = true
        viewModelScope.launch { try { block() } finally { _busy.value = false } }
    }
}
