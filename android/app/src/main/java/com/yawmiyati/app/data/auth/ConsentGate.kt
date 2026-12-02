package com.yawmiyati.app.data.auth

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * The account has not accepted the current consent (18+ and the privacy policy): the server accepts
 * nothing else until it does (403 consent_required). Raised by /auth/me after sign-in or by any 403
 * consent_required; the consent screen replaces everything until the user accepts or signs out.
 */
object ConsentGate {
    const val ERROR_CODE = "consent_required"

    private val _required = MutableStateFlow(false)
    val required: StateFlow<Boolean> = _required.asStateFlow()

    fun require() { _required.value = true }

    fun clear() { _required.value = false }

    fun isRequiredError(httpCode: Int, body: String?): Boolean =
        httpCode == 403 && body?.contains("\"$ERROR_CODE\"") == true
}
