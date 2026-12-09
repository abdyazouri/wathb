package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.api.PhoneCodeSentResponse
import com.yawmiyati.app.data.api.PhoneCodePurpose
import com.yawmiyati.app.data.auth.PhoneCodeRepository
import com.yawmiyati.app.data.auth.PhoneCodeResult
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/** The SMS code is 6 digits; an Arabic keyboard types ٠–٩, which become 0–9. */
const val PHONE_CODE_LENGTH = 6

/** What the code field keeps of what was typed or pasted: digits only (Arabic-Indic → 0–9), at most 6. */
fun sanitizePhoneCode(input: String): String = input.toAsciiDigits().take(PHONE_CODE_LENGTH)

/** «المتابعة دون تأكيد الرقم» appears after this long on the code step without a verification. */
const val SKIP_VERIFICATION_AFTER_MILLIS = 120_000L

/**
 * Registration may go on without a code only when the server does not require one
 * (phone_verification_required false) AND either sending a code failed or the user has
 * waited 2 minutes on the code step. Same rule as iOS.
 */
fun canSkipVerification(required: Boolean, sendFailed: Boolean, elapsedMillis: Long): Boolean =
    !required && (sendFailed || elapsedMillis >= SKIP_VERIFICATION_AFTER_MILLIS)

/** Wait before «إعادة إرسال الرمز» when the server does not say (it sends resend_after: 60). */
private const val DEFAULT_RESEND_SECONDS = 60
/** A phone_token lasts 15 minutes; stop reusing it a little before. */
private const val DEFAULT_TOKEN_SECONDS = 900
private const val TOKEN_MARGIN_MILLIS = 30_000L

/** Server errors after which the phone_token is gone: start again from the phone. */
private val TOKEN_ERRORS = setOf("token", "phone_token", "expired", "no_code", "locked")

/**
 * One SMS code flow: registration (REGISTER), «نسيت كلمة السر؟» (RESET_PASSWORD) or «تأكيد رقمي»
 * (the signed-in account's own phone). The code typed by the user is never kept here.
 */
data class PhoneCodeState(
    val busy: Boolean = false,
    /** A code was sent (or one is still on its way): show the code field. */
    val codeSent: Boolean = false,
    /** When «إعادة إرسال الرمز» is allowed again; null = now (e.g. after send_failed). */
    val resendAtMillis: Long? = null,
    /** The last send-code request failed (any error); cleared by a successful send. */
    val sendFailed: Boolean = false,
    /** When the code step opened (for «المتابعة دون تأكيد الرقم» after 2 minutes); null off the step. */
    val codeStepSinceMillis: Long? = null,
    /** The server's Arabic detail (wrong / expired code, too many tries, sending failed …). */
    val error: String? = null,
    /** The server's detail after sending, e.g. «إذا كان الرقم مسجلاً سيصله رمز.». */
    val notice: String? = null,
    /** After verify (REGISTER, RESET_PASSWORD): the token for [tokenPhone]. */
    val phoneToken: String? = null,
    val tokenPhone: String? = null,
    val tokenExpiresAtMillis: Long? = null,
    /** «تأكيد رقمي»: null until auth/me has loaded. */
    val phoneVerified: Boolean? = null,
    /** «نسيت كلمة السر؟»: the server's success message once the password is changed. */
    val resetDone: String? = null,
)

class PhoneCodeViewModel(
    private val repository: PhoneCodeRepository = PhoneCodeRepository(),
    private val clock: () -> Long = System::currentTimeMillis,
) : ViewModel() {

    private val _state = MutableStateFlow(PhoneCodeState())
    val state: StateFlow<PhoneCodeState> = _state.asStateFlow()

    /** The still-valid token from an earlier verify of this same phone, so a failed registration does not cost a new SMS. */
    fun validToken(phone: String): String? = _state.value.let { s ->
        s.phoneToken?.takeIf { s.tokenPhone == phone.trim() && (s.tokenExpiresAtMillis ?: 0L) > clock() }
    }

    /** POST auth/phone/send-code/ (no account) for [purpose]. */
    fun send(phone: String, purpose: String) {
        val trimmed = phone.trim()
        if (trimmed.isEmpty()) {
            _state.value = _state.value.copy(error = "اكتب رقم هاتفك")
            return
        }
        launchSend { repository.sendCode(trimmed, purpose) }
    }

    /** POST auth/phone/me/send-code/: the signed-in account's own phone. */
    fun sendMine() = launchSend(onError = { if (it.code == "phone") loadMyPhone() }) { repository.sendMyCode() }

    /** POST auth/phone/verify/; [onVerified] gets the phone_token (used once, e.g. by registration). */
    fun verify(phone: String, purpose: String, code: String, onVerified: (String) -> Unit = {}) {
        val trimmed = phone.trim()
        if (!checkCode(code)) return
        _state.value = _state.value.copy(busy = true, error = null)
        viewModelScope.launch {
            when (val r = repository.verifyCode(trimmed, purpose, code)) {
                is PhoneCodeResult.Success -> {
                    _state.value = _state.value.copy(
                        busy = false, codeSent = false, codeStepSinceMillis = null, error = null, notice = null,
                        phoneToken = r.data, tokenPhone = trimmed,
                        tokenExpiresAtMillis = clock() + DEFAULT_TOKEN_SECONDS * 1000L - TOKEN_MARGIN_MILLIS,
                    )
                    onVerified(r.data)
                }
                is PhoneCodeResult.Error -> _state.value = _state.value.copy(busy = false, error = r.message)
            }
        }
    }

    /** POST auth/phone/me/verify/ → the account now has phone_verified. */
    fun verifyMine(code: String, onVerified: () -> Unit = {}) {
        if (!checkCode(code)) return
        _state.value = _state.value.copy(busy = true, error = null)
        viewModelScope.launch {
            when (val r = repository.verifyMyPhone(code)) {
                is PhoneCodeResult.Success -> {
                    _state.value = _state.value.copy(
                        busy = false, codeSent = false, codeStepSinceMillis = null, error = null, notice = null,
                        phoneVerified = true,
                    )
                    onVerified()
                }
                is PhoneCodeResult.Error -> _state.value = _state.value.copy(busy = false, error = r.message)
            }
        }
    }

    /** «تأكيد رقمي»: whether the signed-in account's phone is already confirmed. */
    fun loadMyPhone() {
        viewModelScope.launch {
            repository.me()?.let { _state.value = _state.value.copy(phoneVerified = it.phoneVerified) }
        }
    }

    /** «نسيت كلمة السر؟», last step: the new password twice, with the token from [verify]. */
    fun resetPassword(phone: String, newPassword: String, confirm: String) {
        val problem = when {
            newPassword.length < ChangePasswordRules.MIN_LENGTH ->
                "كلمة المرور الجديدة ${ChangePasswordRules.MIN_LENGTH} أحرف على الأقل"
            newPassword != confirm -> "كلمتا المرور غير متطابقتين"
            else -> null
        }
        if (problem != null) {
            _state.value = _state.value.copy(error = problem)
            return
        }
        val token = validToken(phone)
        if (token == null) {
            // The 15 minutes passed: the server would refuse it.
            forgetToken(error = "انتهت صلاحية التأكيد. أرسل رمزاً جديداً وأعد المحاولة.")
            return
        }
        _state.value = _state.value.copy(busy = true, error = null)
        viewModelScope.launch {
            when (val r = repository.resetPassword(phone.trim(), token, newPassword)) {
                is PhoneCodeResult.Success -> _state.value = _state.value.copy(
                    busy = false, resetDone = r.data, phoneToken = null, tokenPhone = null, tokenExpiresAtMillis = null,
                )
                is PhoneCodeResult.Error ->
                    if (r.code in TOKEN_ERRORS) forgetToken(error = r.message)
                    else _state.value = _state.value.copy(busy = false, error = r.message)
            }
        }
    }

    /** «تغيير الرقم» / back: leave the code step (a later send starts a new code). */
    fun backToForm() {
        _state.value = _state.value.copy(codeSent = false, codeStepSinceMillis = null, error = null, notice = null)
    }

    /** The token was refused or expired: the next attempt sends a new code. */
    fun forgetToken(error: String? = null) {
        _state.value = _state.value.copy(
            busy = false, codeSent = false, codeStepSinceMillis = null, phoneToken = null, tokenPhone = null,
            tokenExpiresAtMillis = null, error = error, notice = null,
        )
    }

    fun clearError() {
        if (_state.value.error != null) _state.value = _state.value.copy(error = null)
    }

    private fun checkCode(code: String): Boolean {
        if (code.length == PHONE_CODE_LENGTH && code.all { it in '0'..'9' }) return true
        _state.value = _state.value.copy(error = "اكتب الرمز المكوّن من ٦ أرقام")
        return false
    }

    private fun launchSend(
        onError: (PhoneCodeResult.Error) -> Unit = {},
        block: suspend () -> PhoneCodeResult<PhoneCodeSentResponse>,
    ) {
        _state.value = _state.value.copy(busy = true, error = null, notice = null)
        viewModelScope.launch {
            when (val r = block()) {
                is PhoneCodeResult.Success -> _state.value = _state.value.copy(
                    busy = false, codeSent = true, sendFailed = false, error = null, notice = r.data.detail,
                    codeStepSinceMillis = _state.value.codeStepSinceMillis ?: clock(),
                    resendAtMillis = clock() + (r.data.resendAfter ?: DEFAULT_RESEND_SECONDS) * 1000L,
                )
                is PhoneCodeResult.Error -> {
                    // «انتظر قبل طلب رمز جديد»: a code sent a moment ago is still on its way.
                    val codeSent = _state.value.codeSent || r.code == "cooldown"
                    _state.value = _state.value.copy(
                        busy = false,
                        codeSent = codeSent,
                        codeStepSinceMillis = if (codeSent) _state.value.codeStepSinceMillis ?: clock() else null,
                        sendFailed = true,
                        error = r.message,
                        // Only the server's retry_after (429 limits) delays a new request. A failed send
                        // (502 send_failed, no retry_after) does not count, so «إعادة إرسال الرمز» is enabled at once.
                        resendAtMillis = r.retryAfterSeconds?.let { clock() + it * 1000L },
                    )
                    onError(r)
                }
            }
        }
    }

    companion object {
        const val REGISTER = PhoneCodePurpose.REGISTER
        const val RESET_PASSWORD = PhoneCodePurpose.RESET_PASSWORD
    }
}
