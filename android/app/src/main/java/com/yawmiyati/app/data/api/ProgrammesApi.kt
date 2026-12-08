package com.yawmiyati.app.data.api

import retrofit2.Response
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

/** Institution programmes: the support payments an institution recorded for this business. */
interface ProgrammesApi {
    @GET("programmes/support-payments/")
    suspend fun listSupportPayments(): Response<List<SupportPaymentResponse>>

    /** 200 the updated payment; 409 already answered; 404 not mine. */
    @POST("programmes/support-payments/{id}/confirm/")
    suspend fun confirmSupportPayment(@Path("id") id: String): Response<SupportPaymentResponse>

    @POST("programmes/support-payments/{id}/not-received/")
    suspend fun reportSupportPaymentNotReceived(@Path("id") id: String): Response<SupportPaymentResponse>
}
