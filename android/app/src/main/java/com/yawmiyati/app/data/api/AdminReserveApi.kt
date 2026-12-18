package com.yawmiyati.app.data.api

import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

/** «الرصيد المحجوز» for the admin (backend reserve/admin_urls.py under admin/reserve/). */
interface AdminReserveApi {
    /** The rule sentences of the admin's screens, and the batch payout buttons (none until a provider is on). */
    @GET("admin/reserve/rules/")
    suspend fun rules(): Response<ReserveRules>

    /** The open «أعلمنا بتحويلك» and the latest top-ups. */
    @GET("admin/reserve/topups/")
    suspend fun topUps(): Response<ReserveTopUps>

    @POST("admin/reserve/topups/")
    suspend fun recordTopUp(@Body body: ReserveTopUpRequest): Response<ReserveTopUpResult>

    @POST("admin/reserve/topups/{id}/void/")
    suspend fun voidTopUp(@Path("id") id: Int, @Body body: ReasonRequest): Response<ReserveTopUp>

    @POST("admin/reserve/claims/{id}/reject/")
    suspend fun rejectClaim(@Path("id") id: Int, @Body body: NoteRequest): Response<ReserveClaim>

    /** status: QUEUED | HELD | SHORT | SENT; null is everything not yet sent. The oldest due first. */
    @GET("admin/reserve/payouts/")
    suspend fun payouts(@Query("status") status: String? = null): Response<List<ReservePayout>>

    @POST("admin/reserve/payouts/{id}/sent/")
    suspend fun payoutSent(@Path("id") id: Int, @Body body: ReferenceFeeRequest): Response<ReservePayout>

    @POST("admin/reserve/payouts/{id}/failed/")
    suspend fun payoutFailed(@Path("id") id: Int, @Body body: ReasonRequest): Response<ReservePayout>

    /** decision: "pay" | "release", once no dispute is open on the day. */
    @POST("admin/reserve/payouts/{id}/decide/")
    suspend fun payoutDecide(@Path("id") id: Int, @Body body: DecisionRequest): Response<ReservePayout>

    /** A provider button the server offered on one payout. */
    @POST("admin/reserve/payouts/{id}/actions/{key}/")
    suspend fun payoutAction(@Path("id") id: Int, @Path("key") key: String): Response<ServerActionResult>

    /** A provider button the server offered for all queued payouts. */
    @POST("admin/reserve/payouts/batch/{key}/")
    suspend fun payoutBatchAction(@Path("key") key: String): Response<ServerActionResult>

    /** status: DUE (default) | SENT | CANCELLED; the earliest due first. */
    @GET("admin/reserve/refunds/")
    suspend fun refunds(@Query("status") status: String = "DUE"): Response<List<ReserveRefundResponse>>

    @POST("admin/reserve/refunds/{id}/sent/")
    suspend fun refundSent(@Path("id") id: Int, @Body body: RefundSentRequest): Response<ReserveRefundResponse>

    @POST("admin/reserve/refunds/{id}/cancel/")
    suspend fun refundCancel(@Path("id") id: Int, @Body body: ReasonRequest): Response<ReserveRefundResponse>

    @GET("admin/reserve/weeks/")
    suspend fun weeks(): Response<List<ReserveWeekRow>>

    @GET("admin/reserve/reconciliation/")
    suspend fun reconciliation(): Response<ReserveReconciliation>

    /** One count of every active account. */
    @POST("admin/reserve/reconciliation/")
    suspend fun recordCount(@Body body: CountRequest): Response<ReserveCount>

    @POST("admin/reserve/accounts/")
    suspend fun addMoneyAccount(@Body body: MoneyAccountRequest): Response<MoneyAccountRow>

    @POST("admin/reserve/operating/")
    suspend fun recordOperating(@Body body: OperatingRequest): Response<OperatingAck>
}
