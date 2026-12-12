package com.yawmiyati.app.data.api

import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST

interface WorkersApi {
    @GET("workers/profile/")
    suspend fun getProfile(): Response<WorkerProfileResponse>

    @PATCH("workers/profile/")
    suspend fun updateProfile(@Body request: WorkerProfileUpdateRequest): Response<WorkerProfileResponse>

    @GET("workers/applications/")
    suspend fun listApplications(): Response<PaginatedResponse<JobApplicationResponse>>

    // ── «محفظة استلام الأجر» (only while app/config/ says wage_wallet_choice_enabled) ──
    @GET("workers/wage-wallet/")
    suspend fun getWageWallet(): Response<WageWalletResponse>

    @POST("workers/wage-wallet/send-code/")
    suspend fun sendWageWalletCode(): Response<PhoneCodeSentResponse>

    @POST("workers/wage-wallet/")
    suspend fun changeWageWallet(@Body request: WageWalletChangeRequest): Response<WageWalletResponse>
}
