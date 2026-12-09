package com.yawmiyati.app.data.api

import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST

interface AuthApi {
    @POST("auth/login/")
    suspend fun login(@Body request: LoginRequest): Response<LoginResponse>

    @POST("auth/register/")
    suspend fun registerWorker(@Body request: RegisterWorkerRequest): Response<RegisterResponse>

    @POST("auth/register/")
    suspend fun registerBusiness(@Body request: RegisterBusinessRequest): Response<RegisterResponse>

    @POST("auth/token/refresh/")
    suspend fun refreshToken(@Body request: RefreshRequest): Response<RefreshResponse>

    @POST("auth/logout/")
    suspend fun logout(@Body request: LogoutRequest): Response<Unit>

    @GET("auth/me/")
    suspend fun me(): Response<UserResponse>

    @POST("auth/delete-account/")
    suspend fun deleteAccount(@Body request: DeleteAccountRequest): Response<Unit>

    /** A signed-in worker or business accepts the current consent (ConsentScreen). */
    @POST("auth/consent/")
    suspend fun acceptConsent(@Body request: ConsentRequest): Response<Unit>

    @POST("auth/change-password/")
    suspend fun changePassword(@Body request: ChangePasswordRequest): Response<Unit>

    // ── SMS phone codes (only used when app/config/ says sms_otp_enabled) ──

    @POST("auth/phone/send-code/")
    suspend fun sendPhoneCode(@Body request: SendPhoneCodeRequest): Response<PhoneCodeSentResponse>

    @POST("auth/phone/verify/")
    suspend fun verifyPhoneCode(@Body request: VerifyPhoneCodeRequest): Response<PhoneTokenResponse>

    /** The signed-in account's own phone; no body. */
    @POST("auth/phone/me/send-code/")
    suspend fun sendMyPhoneCode(): Response<PhoneCodeSentResponse>

    @POST("auth/phone/me/verify/")
    suspend fun verifyMyPhone(@Body request: MyPhoneCodeRequest): Response<UserResponse>

    @POST("auth/password/reset/")
    suspend fun resetPassword(@Body request: PasswordResetRequest): Response<DetailResponse>
}

/** Sign-out; with this device's push token the server stops pushing to it. */
data class LogoutRequest(
    val refresh: String,
    @com.google.gson.annotations.SerializedName("device_token") val deviceToken: String? = null,
)
