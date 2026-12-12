package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.PhoneCodeSentResponse
import com.yawmiyati.app.data.api.WageWalletChangeRequest
import com.yawmiyati.app.data.api.WageWalletResponse
import com.yawmiyati.app.data.auth.PhoneCodeRepository
import com.yawmiyati.app.data.auth.PhoneCodeResult
import com.yawmiyati.app.data.api.SessionRefreshUnavailableException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import retrofit2.Response

/**
 * The request for a change: the typed number as 0–9 ("" keeps the registered phone), and exactly one proof: the SMS
 * code when [verification] is "sms", else the current password. The code and the password are never kept.
 */
fun wageWalletRequest(
    provider: String,
    useRegisteredPhone: Boolean,
    typedWallet: String,
    verification: String,
    code: String,
    password: String,
): WageWalletChangeRequest {
    val wallet = if (useRegisteredPhone) "" else typedWallet.trim().let { t ->
        val digits = t.toAsciiDigits()
        if (t.startsWith("+")) "+$digits" else digits
    }
    return if (verification == "sms") WageWalletChangeRequest(provider, wallet, code = sanitizePhoneCode(code))
    else WageWalletChangeRequest(provider, wallet, currentPassword = password)
}

/** What the profile shows: «Jawwal Pay: رقمك المسجّل» or «PalPay: 0569 123 987». */
fun wageWalletSummary(wallet: WageWalletResponse, localPhone: (String) -> String): String =
    "${wallet.providerName}: ${if (wallet.usesRegisteredPhone) "رقمك المسجّل" else localPhone(wallet.wallet)}"

data class WageWalletState(
    val wallet: WageWalletResponse? = null,
    val busy: Boolean = false,
    val codeSent: Boolean = false,
    val error: String? = null,
    /** Set once a change is saved; the dialog closes. */
    val saved: Boolean = false,
)

open class WageWalletRepository {
    private val api by lazy { ApiClient.workersApi }

    open suspend fun load(): PhoneCodeResult<WageWalletResponse> = call { api.getWageWallet() }
    open suspend fun sendCode(): PhoneCodeResult<PhoneCodeSentResponse> = call { api.sendWageWalletCode() }
    open suspend fun change(request: WageWalletChangeRequest): PhoneCodeResult<WageWalletResponse> =
        call { api.changeWageWallet(request) }

    private suspend fun <T> call(block: suspend () -> Response<T>): PhoneCodeResult<T> = try {
        val response = block()
        val body = response.body()
        if (response.isSuccessful && body != null) PhoneCodeResult.Success(body)
        else PhoneCodeRepository.errorFromBody(response.errorBody()?.string())
    } catch (e: Exception) {
        PhoneCodeResult.Error(
            if (e is SessionRefreshUnavailableException) e.message ?: PhoneCodeRepository.NETWORK_MESSAGE
            else PhoneCodeRepository.NETWORK_MESSAGE
        )
    }
}

class WageWalletViewModel(private val repository: WageWalletRepository = WageWalletRepository()) : ViewModel() {
    private val _state = MutableStateFlow(WageWalletState())
    val state: StateFlow<WageWalletState> = _state.asStateFlow()

    fun load() {
        viewModelScope.launch {
            when (val r = repository.load()) {
                is PhoneCodeResult.Success -> _state.value = _state.value.copy(wallet = r.data)
                is PhoneCodeResult.Error -> _state.value = _state.value.copy(error = r.message)
            }
        }
    }

    fun sendCode() {
        _state.value = _state.value.copy(busy = true, error = null)
        viewModelScope.launch {
            _state.value = when (val r = repository.sendCode()) {
                is PhoneCodeResult.Success -> _state.value.copy(busy = false, codeSent = true)
                is PhoneCodeResult.Error -> _state.value.copy(busy = false, error = r.message)
            }
        }
    }

    fun save(request: WageWalletChangeRequest) {
        _state.value = _state.value.copy(busy = true, error = null)
        viewModelScope.launch {
            _state.value = when (val r = repository.change(request)) {
                is PhoneCodeResult.Success ->
                    _state.value.copy(wallet = r.data, busy = false, codeSent = false, saved = true)
                is PhoneCodeResult.Error -> _state.value.copy(busy = false, error = r.message)
            }
        }
    }

    fun reset() {
        _state.value = _state.value.copy(busy = false, codeSent = false, error = null, saved = false)
    }
}
