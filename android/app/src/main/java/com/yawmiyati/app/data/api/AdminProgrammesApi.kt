package com.yawmiyati.app.data.api

import okhttp3.RequestBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

/**
 * «المؤسسات والبرامج» for the admin: every request of iOS API+Programmes.swift, API+WathbMoney.swift and
 * DemoReserveClockSection.swift (backend reporting/admin_urls.py). A one-time link returned here is shown once and
 * never kept.
 */
interface AdminProgrammesApi {
    // ── institutions ──

    @GET("admin/institutions/")
    suspend fun institutions(): Response<List<InstitutionRow>>

    @POST("admin/institutions/")
    suspend fun createInstitution(@Body body: InstitutionCreateRequest): Response<InstitutionRow>

    @GET("admin/institutions/{id}/")
    suspend fun institution(@Path("id") id: Int): Response<InstitutionDetail>

    @POST("admin/institutions/{id}/members/")
    suspend fun createMember(@Path("id") institution: Int, @Body body: MemberCreateRequest): Response<MemberLink>

    /** A fresh one-time link; every earlier unused link of the member stops working. */
    @POST("admin/institutions/{id}/members/{member}/new-link/")
    suspend fun newMemberLink(@Path("id") institution: Int, @Path("member") member: Int): Response<MemberLink>

    // ── programmes ──

    @GET("admin/programmes/")
    suspend fun programmes(): Response<List<ProgrammeInfo>>

    @GET("admin/programmes/{id}/")
    suspend fun programme(@Path("id") id: Int): Response<ProgrammeInfo>

    @POST("admin/programmes/")
    suspend fun createProgramme(@Body body: ProgrammeCreateRequest): Response<ProgrammeInfo>

    @PATCH("admin/programmes/{id}/")
    suspend fun updateProgramme(@Path("id") id: Int, @Body body: ProgrammePatchRequest): Response<ProgrammeInfo>

    /** Before the programme exists (step «المنشآت» of «برنامج جديد»). */
    @GET("admin/programmes/suggested-businesses/")
    suspend fun suggestedBusinesses(
        @Query("category") category: String,
        @Query("start_date") start: String,
        @Query("end_date") end: String,
    ): Response<List<SuggestedBusiness>>

    @GET("admin/programmes/{id}/suggested-businesses/")
    suspend fun suggestedBusinesses(@Path("id") programme: Int): Response<List<SuggestedBusiness>>

    @POST("admin/programmes/{id}/businesses/")
    suspend fun addBusinesses(@Path("id") programme: Int, @Body body: BusinessIdsRequest): Response<List<ProgrammeMembership>>

    @POST("admin/programmes/{id}/businesses/{membership}/leave/")
    suspend fun endParticipation(
        @Path("id") programme: Int,
        @Path("membership") membership: Int,
        @Body body: LeaveRequest,
    ): Response<ProgrammeMembership>

    /** The business agreed (how, in the note) that the institution sees its support wallet in the payments file. */
    @POST("admin/programmes/{id}/businesses/{membership}/payout-consent/")
    suspend fun recordPayoutConsent(
        @Path("id") programme: Int,
        @Path("membership") membership: Int,
        @Body body: NoteRequest,
    ): Response<ProgrammeMembership>

    @POST("admin/programmes/{id}/businesses/{membership}/payout-consent/withdraw/")
    suspend fun withdrawPayoutConsent(
        @Path("id") programme: Int,
        @Path("membership") membership: Int,
        @Body body: NoteRequest,
    ): Response<ProgrammeMembership>

    @GET("admin/programmes/{id}/summary/")
    suspend fun programmeSummary(@Path("id") id: Int): Response<ProgrammeSummary>

    /** The demo service only (app config demo_mode). */
    @POST("admin/demo/simulate-week/")
    suspend fun simulateWeek(@Body body: SimulateWeekRequest): Response<SimulatedWeek>

    // ── «وَثْب يدفع عنكم»: the programme's balance ──

    @GET("admin/programmes/{id}/money/")
    suspend fun wathbMoney(@Path("id") programme: Int): Response<WathbMoney>

    @POST("admin/programmes/{id}/money/incoming/")
    suspend fun recordIncoming(@Path("id") programme: Int, @Body body: MoneyEntryRequest): Response<WathbMoney>

    @POST("admin/programmes/{id}/money/returns/")
    suspend fun recordReturn(@Path("id") programme: Int, @Body body: MoneyEntryRequest): Response<WathbMoney>

    @POST("admin/programmes/{id}/money/keep-for-next/")
    suspend fun keepForNext(@Path("id") programme: Int, @Body body: NoteRequest): Response<WathbMoney>

    @POST("admin/programmes/{id}/money/carry/")
    suspend fun carry(@Path("id") programme: Int, @Body body: CarryRequest): Response<WathbMoney>

    /** «إلغاء البرنامج قبل بدايته»: any programme, before its start; the programme as cancelled. */
    @POST("admin/programmes/{id}/cancel/")
    suspend fun cancelProgrammeBeforeStart(@Path("id") programme: Int, @Body body: NoteRequest): Response<ProgrammeInfo>

    @POST("admin/programmes/{id}/money/cancel/")
    suspend fun cancelProgramme(@Path("id") programme: Int, @Body body: NoteRequest): Response<WathbMoney>

    @POST("admin/programmes/{id}/money/entries/{entry}/void/")
    suspend fun voidMoneyEntry(
        @Path("id") programme: Int,
        @Path("entry") entry: Int,
        @Body body: ReasonRequest,
    ): Response<WathbMoney>

    // ── the demo service's reserve clock (routed only there) ──

    @GET("admin/demo/reserve-clock/")
    suspend fun demoClock(@Query("programme") programme: Int): Response<DemoClockState>

    @POST("admin/demo/reserve-clock/")
    suspend fun moveDemoClock(@Body body: DemoClockRequest): Response<DemoClockState>

    // ── businesses ──

    /** A ProgrammeProfileRequest body: every key sent, capacity null included (it clears it). */
    @PATCH("admin/businesses/{id}/programme-profile/")
    suspend fun setProgrammeProfile(@Path("id") business: Int, @Body body: RequestBody): Response<ProgrammeProfile>
}
