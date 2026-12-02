package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.YawmiyatiApp
import com.yawmiyati.app.data.auth.AuthRepository
import com.yawmiyati.app.data.auth.AuthResult
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

sealed interface ConsentUpdateState {
    object Idle : ConsentUpdateState
    object Loading : ConsentUpdateState
    object Done : ConsentUpdateState
    data class Error(val message: String) : ConsentUpdateState
}

/** The consent screen for a signed-in account (ConsentGate): records the current version on the server. */
class ConsentUpdateViewModel : ViewModel() {
    private val repo = AuthRepository(YawmiyatiApp.instance.tokenManager)
    private val _state = MutableStateFlow<ConsentUpdateState>(ConsentUpdateState.Idle)
    val state: StateFlow<ConsentUpdateState> = _state.asStateFlow()

    fun accept(version: Int) {
        _state.value = ConsentUpdateState.Loading
        viewModelScope.launch {
            _state.value = when (val r = repo.acceptConsent(version)) {
                is AuthResult.Success -> ConsentUpdateState.Done
                is AuthResult.Error -> ConsentUpdateState.Error(r.message)
            }
        }
    }

    fun logout(onDone: () -> Unit) {
        viewModelScope.launch { repo.logout(); onDone() }
    }
}
