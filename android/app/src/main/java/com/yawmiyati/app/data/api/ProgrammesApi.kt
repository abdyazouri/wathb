package com.yawmiyati.app.data.api

import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

/** «دفعات الدعم»: weekly payments an institution recorded for this business, and daily support from the Wathb fund. */
interface ProgrammesApi {
    @GET("programmes/support-payments/")
    suspend fun listSupportPayments(): Response<List<SupportPaymentResponse>>

    /** 200 the updated payment; 409 already answered; 404 not mine. */
    @POST("programmes/support-payments/{id}/confirm/")
    suspend fun confirmSupportPayment(@Path("id") id: String): Response<SupportPaymentResponse>

    @POST("programmes/support-payments/{id}/not-received/")
    suspend fun reportSupportPaymentNotReceived(@Path("id") id: String): Response<SupportPaymentResponse>

    /** The business's days of fund support, newest first. 404 on servers without daily support. */
    @GET("programmes/daily-support/")
    suspend fun listDailySupport(): Response<List<DailySupportResponse>>

    /** 200 the updated day; 409 already answered; 404 not found. */
    @POST("programmes/daily-support/{paymentId}/confirm/")
    suspend fun confirmDailySupport(@Path("paymentId") paymentId: Int): Response<DailySupportResponse>

    @POST("programmes/daily-support/{paymentId}/not-received/")
    suspend fun reportDailySupportNotReceived(@Path("paymentId") paymentId: Int): Response<DailySupportResponse>

    /** «الرصيد المحجوز»: the balance per programme, the seats and Wathb's merchant wallet. 404 on older servers. */
    @GET("programmes/reserve/")
    suspend fun reserve(): Response<ReserveSummaryResponse>

    /** «أعلمنا بتحويلك»: for the admin to match; it adds nothing by itself. */
    @POST("programmes/reserve/notify-transfer/")
    suspend fun notifyReserveTransfer(@Body body: ReserveTransferNotice): Response<ReserveClaimAck>

    /** The free balance back to the last wallet the business paid from. */
    @POST("programmes/reserve/refund/")
    suspend fun requestReserveRefund(@Body body: ProgrammeIdRequest): Response<ReserveRefundResponse>
}
