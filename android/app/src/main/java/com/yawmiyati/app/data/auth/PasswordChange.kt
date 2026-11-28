package com.yawmiyati.app.data.auth

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * The account has a temporary password from an admin: the server accepts nothing but choosing a
 * new one («اختر كلمة مرور جديدة»). Raised by /auth/me after sign-in or by any 403
 * password_change_required. The temporary password typed at sign-in is kept in memory only,
 * so the user does not type it twice; it is never saved.
 */
object PasswordChange {
    const val ERROR_CODE = "password_change_required"

    private val _required = MutableStateFlow(false)
    val required: StateFlow<Boolean> = _required.asStateFlow()

    @Volatile var temporaryPassword: String? = null
        private set

    fun require(temporary: String? = null) {
        if (temporary != null) temporaryPassword = temporary
        _required.value = true
    }

    /** The remembered temporary password was refused: ask the user for it. */
    fun forgetTemporary() { temporaryPassword = null }

    fun clear() {
        temporaryPassword = null
        _required.value = false
    }

    fun isRequiredError(httpCode: Int, body: String?): Boolean =
        httpCode == 403 && body?.contains("\"$ERROR_CODE\"") == true
}
