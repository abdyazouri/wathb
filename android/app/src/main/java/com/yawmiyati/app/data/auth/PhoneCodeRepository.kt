package com.yawmiyati.app.data.auth

import com.google.gson.Gson
import com.google.gson.JsonObject
import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.ApiErrors
import com.yawmiyati.app.data.api.MyPhoneCodeRequest
import com.yawmiyati.app.data.api.PasswordResetRequest
import com.yawmiyati.app.data.api.PhoneCodeSentResponse
import com.yawmiyati.app.data.api.SendPhoneCodeRequest
import com.yawmiyati.app.data.api.SessionRefreshUnavailableException
import com.yawmiyati.app.data.api.UserResponse
import com.yawmiyati.app.data.api.VerifyPhoneCodeRequest
import retrofit2.Response

sealed class PhoneCodeResult<out T> {
    data class Success<T>(val data: T) : PhoneCodeResult<T>()
    data class Error(
        /** The server's Arabic detail (or a network message): shown as is. */
        val message: String,
        /** The server's "error": cooldown, hourly, daily, ip, send_failed, disabled, phone, wrong, expired,
         *  locked, no_code, token, new_password, test_account … Null for a network failure. */
        val code: String? = null,
        val retryAfterSeconds: Int? = null,
    ) : PhoneCodeResult<Nothing>()
}

/** SMS codes for registration, «نسيت كلمة السر؟» and «تأكيد رقمي». Codes and tokens are never kept or logged here. */
open class PhoneCodeRepository {
    private val api by lazy { ApiClient.authApi }

    open suspend fun sendCode(phone: String, purpose: String): PhoneCodeResult<PhoneCodeSentResponse> =
        call { api.sendPhoneCode(SendPhoneCodeRequest(phone, purpose)) }

    /** The phone_token for [phone] and [purpose]. */
    open suspend fun verifyCode(phone: String, purpose: String, code: String): PhoneCodeResult<String> =
        when (val r = call { api.verifyPhoneCode(VerifyPhoneCodeRequest(phone, purpose, code)) }) {
            is PhoneCodeResult.Success -> PhoneCodeResult.Success(r.data.phoneToken)
            is PhoneCodeResult.Error -> r
        }

    open suspend fun sendMyCode(): PhoneCodeResult<PhoneCodeSentResponse> = call { api.sendMyPhoneCode() }

    open suspend fun verifyMyPhone(code: String): PhoneCodeResult<UserResponse> =
        call { api.verifyMyPhone(MyPhoneCodeRequest(code)) }

    /** The server's «تم تغيير كلمة المرور. سجّل الدخول بها.». */
    open suspend fun resetPassword(phone: String, phoneToken: String, newPassword: String): PhoneCodeResult<String> =
        when (val r = call { api.resetPassword(PasswordResetRequest(phone, phoneToken, newPassword)) }) {
            is PhoneCodeResult.Success -> PhoneCodeResult.Success(r.data.detail ?: "تم تغيير كلمة المرور. سجّل الدخول بها.")
            is PhoneCodeResult.Error -> r
        }

    /** The signed-in account (for phone_verified); null when it could not load. */
    open suspend fun me(): UserResponse? = try {
        api.me().takeIf { it.isSuccessful }?.body()
    } catch (_: Exception) {
        null
    }

    private suspend fun <T> call(block: suspend () -> Response<T>): PhoneCodeResult<T> = try {
        val response = block()
        val body = response.body()
        if (response.isSuccessful && body != null) PhoneCodeResult.Success(body) else error(response)
    } catch (e: Exception) {
        PhoneCodeResult.Error(
            if (e is SessionRefreshUnavailableException) e.message ?: NETWORK_MESSAGE else NETWORK_MESSAGE
        )
    }

    private fun error(response: Response<*>): PhoneCodeResult.Error = errorFromBody(response.errorBody()?.string())

    companion object {
        const val NETWORK_MESSAGE = "تعذّر الاتصال بالخادم. تحقّق من الإنترنت ثم حاول مرة أخرى."

        /** {"error", "detail", "retry_after"?} → the error shown to the user. */
        fun errorFromBody(raw: String?): PhoneCodeResult.Error {
            val json = runCatching { Gson().fromJson(raw, JsonObject::class.java) }.getOrNull()
            return PhoneCodeResult.Error(
                message = ApiErrors.message(raw),
                code = runCatching { json?.get("error")?.takeIf { it.isJsonPrimitive }?.asString }.getOrNull(),
                retryAfterSeconds = runCatching { json?.get("retry_after")?.takeIf { it.isJsonPrimitive }?.asInt }.getOrNull(),
            )
        }
    }
}
