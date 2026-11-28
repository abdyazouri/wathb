package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.YawmiyatiApp
import com.yawmiyati.app.data.auth.AuthRepository
import com.yawmiyati.app.data.auth.AuthResult
import com.yawmiyati.app.data.auth.PasswordChange
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

sealed interface ChangePasswordState {
    object Idle : ChangePasswordState
    object Loading : ChangePasswordState
    object Done : ChangePasswordState
    data class Error(val message: String) : ChangePasswordState
}

object ChangePasswordRules {
    const val MIN_LENGTH = 8

    /** The first problem with the form, or null when it can be sent. */
    fun problem(current: String, new: String, confirm: String): String? = when {
        current.isBlank() -> "اكتب كلمة المرور المؤقتة التي أعطاك إياها فريق وَثْب"
        new.length < MIN_LENGTH -> "كلمة المرور الجديدة ${MIN_LENGTH} أحرف على الأقل"
        new != confirm -> "كلمتا المرور غير متطابقتين"
        new == current -> "اختر كلمة مرور مختلفة عن المؤقتة"
        else -> null
    }
}

class ChangePasswordViewModel : ViewModel() {
    private val repo = AuthRepository(YawmiyatiApp.instance.tokenManager)
    private val _state = MutableStateFlow<ChangePasswordState>(ChangePasswordState.Idle)
    val state: StateFlow<ChangePasswordState> = _state.asStateFlow()

    /** Null when the temporary password from sign-in is not in memory (the screen then asks for it). */
    val rememberedTemporary: String? get() = PasswordChange.temporaryPassword

    fun submit(current: String, new: String, confirm: String) {
        ChangePasswordRules.problem(current, new, confirm)?.let { _state.value = ChangePasswordState.Error(it); return }
        _state.value = ChangePasswordState.Loading
        viewModelScope.launch {
            _state.value = when (val r = repo.changePassword(current, new)) {
                is AuthResult.Success -> ChangePasswordState.Done
                is AuthResult.Error -> ChangePasswordState.Error(r.message)
            }
        }
    }

    fun logout(onDone: () -> Unit) {
        viewModelScope.launch { repo.logout(); onDone() }
    }
}
