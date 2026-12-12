package com.yawmiyati.app.data.auth

import com.yawmiyati.app.data.api.AppConfigResponse
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * SMS phone codes, switched on by the server's app/config/ (sms_otp_enabled). While it is false
 * (the default, also when the config could not load) the app shows none of the code flows:
 * registration has no code step, «نسيت كلمة السر؟» falls back to WhatsApp support, and the
 * profile shows no «تأكيد رقمي».
 */
object SmsOtp {
    private val _enabled = MutableStateFlow(false)
    val enabled: StateFlow<Boolean> = _enabled.asStateFlow()

    private val _phoneVerificationRequired = MutableStateFlow(false)
    val phoneVerificationRequired: StateFlow<Boolean> = _phoneVerificationRequired.asStateFlow()

    fun apply(config: AppConfigResponse) {
        _enabled.value = config.smsOtpEnabled
        _phoneVerificationRequired.value = config.smsOtpEnabled && config.phoneVerificationRequired
        WageWalletChoice.apply(config)
    }
}

/**
 * «محفظة استلام الأجر» (app/config/ wage_wallet_choice_enabled). While it is false (the default, also when the
 * config could not load) the worker's profile does not show it, and the server refuses changes anyway.
 */
object WageWalletChoice {
    private val _enabled = MutableStateFlow(false)
    val enabled: StateFlow<Boolean> = _enabled.asStateFlow()

    fun apply(config: AppConfigResponse) {
        _enabled.value = config.wageWalletChoiceEnabled
    }
}
