package com.yawmiyati.app.data.api

import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

/** «صندوق وَثْب»: every request of iOS API+Fund.swift (backend fund/admin_urls.py). A null query is left out. */
interface AdminFundApi {
    @GET("admin/fund/campaigns/")
    suspend fun campaigns(): Response<List<FundCampaign>>

    @POST("admin/fund/campaigns/")
    suspend fun createCampaign(@Body body: CampaignCreateRequest): Response<FundCampaign>

    @POST("admin/fund/campaigns/{id}/status/")
    suspend fun setCampaignStatus(@Path("id") id: Int, @Body body: StatusRequest): Response<FundCampaign>

    /** state: in_transit | received | unassigned (null: all). */
    @GET("admin/fund/donations/")
    suspend fun donations(@Query("state") state: String?): Response<List<FundDonation>>

    @POST("admin/fund/donations/{id}/category/")
    suspend fun setDonationCategory(@Path("id") id: Int, @Body body: CategoryRequest): Response<FundDonation>

    @POST("admin/fund/donations/{id}/new-reference/")
    suspend fun newDonationReference(@Path("id") id: Int): Response<FundDonation>

    @GET("admin/fund/donations/direct/")
    suspend fun directDonationOptions(): Response<DirectDonationOptions>

    @POST("admin/fund/donations/direct/")
    suspend fun recordDirectDonation(@Body body: DirectDonationRequest): Response<FundDonation>

    /** A direct donation recorded by mistake, before use: reversing entries, never a deletion. */
    @POST("admin/fund/donations/{id}/reverse/")
    suspend fun reverseDonation(@Path("id") id: Int, @Body body: ReasonRequest): Response<FundDonation>

    /** The business-days «جاهز للدفع» as CSV (wallet, provider, confirmed and counted workers, rate), last 21 days. */
    @GET("admin/fund/daily/ready.csv")
    suspend fun dailyReadyFile(@Query("programme") programme: Int?): Response<ResponseBody>

    /** «تم الحل» for a daily payment the business marked «لم يصلني» (a required note). */
    @POST("admin/fund/daily/payments/{id}/resolve/")
    suspend fun resolveDailyPayment(@Path("id") id: Int, @Body body: NotesRequest): Response<BusinessDayInfo>

    @GET("admin/fund/transfers/")
    suspend fun transfers(): Response<List<FundTransfer>>

    @POST("admin/fund/transfers/")
    suspend fun recordTransfer(@Body body: TransferCreateRequest): Response<FundTransfer>

    @GET("admin/fund/pools/")
    suspend fun pools(): Response<FundPools>

    @GET("admin/fund/outbox/")
    suspend fun outbox(): Response<List<FundOutboxEmail>>

    @GET("admin/fund/outbox/sending/")
    suspend fun outboxSending(): Response<OutboxSending>

    /** «إرسال مرة أخرى»: a failed email gets five new attempts, the first one now. */
    @POST("admin/fund/outbox/{id}/resend/")
    suspend fun resendOutboxEmail(@Path("id") id: Int): Response<FundOutboxEmail>

    @POST("admin/fund/outbox/test/")
    suspend fun sendTestEmail(@Body body: TestEmailRequest): Response<TestEmailResult>

    @GET("admin/fund/settings/")
    suspend fun settings(): Response<FundSettingsData>

    @PATCH("admin/fund/settings/")
    suspend fun saveSettings(@Body body: FundSettingsData): Response<FundSettingsData>

    /** The demo service only: a signed donation through the real webhook handler. */
    @POST("admin/fund/demo/simulate-donation/")
    suspend fun simulateDonation(@Body body: SimulateDonationRequest): Response<FundDonation>

    // ── the weekly check ──

    @GET("admin/fund/check/preview/")
    suspend fun checkPreview(): Response<CheckPreview>

    @GET("admin/fund/check/history/")
    suspend fun checkHistory(): Response<List<CheckRecord>>

    /** weekStart (a Saturday): the demo service only. */
    @POST("admin/fund/check/run/")
    suspend fun runCheck(@Body body: CheckRunRequest): Response<CheckRecord>

    @GET("admin/fund/programmes/{id}/")
    suspend fun programme(@Path("id") id: Int): Response<FundProgrammeStatus>

    @GET("admin/fund/weeks/{id}/")
    suspend fun week(@Path("id") id: Int): Response<FundWeekDetail>

    /** The demo service only. */
    @POST("admin/fund/weeks/{id}/settle-now/")
    suspend fun settleWeekNow(@Path("id") id: Int): Response<FundWeek>

    // ── daily support payments ──

    @GET("admin/fund/daily/")
    suspend fun daily(@Query("programme") programme: Int?): Response<List<DailyGroup>>

    @POST("admin/fund/daily/pay/")
    suspend fun payBusinessDay(@Body body: DailyPayRequest): Response<BusinessDayInfo>

    /** On the business's word; the worker is told and may dispute. */
    @POST("admin/fund/daily/absent/")
    suspend fun markAbsent(@Body body: AbsentRequest): Response<BusinessDayInfo>
}
