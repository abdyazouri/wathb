package com.yawmiyati.app.data.api

import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

interface AdminApi {
    @GET("admin/businesses/")
    suspend fun listBusinesses(
        @Query("verification_status") status: String? = null
    ): Response<PaginatedResponse<AdminBusinessProfile>>

    @PATCH("admin/businesses/{pk}/verify/")
    suspend fun verifyBusiness(
        @Path("pk") pk: Int,
        @Body request: AdminVerifyRequest
    ): Response<AdminBusinessProfile>

    @GET("admin/workers/")
    suspend fun listWorkers(
        @Query("is_verified") isVerified: Boolean? = null,
        @Query("search") search: String? = null
    ): Response<PaginatedResponse<AdminWorkerProfile>>

    /** A temporary password (shown to the admin once); the user must then choose a new one. */
    @POST("admin/businesses/{pk}/reset-password/")
    suspend fun resetBusinessPassword(@Path("pk") pk: Int): Response<TemporaryPasswordResponse>

    @POST("admin/workers/{pk}/reset-password/")
    suspend fun resetWorkerPassword(@Path("pk") pk: Int): Response<TemporaryPasswordResponse>

    @PATCH("admin/workers/{pk}/verify/")
    suspend fun verifyWorker(
        @Path("pk") pk: Int,
        @Body request: AdminWorkerActionRequest
    ): Response<AdminWorkerProfile>

    /** Every business's jobs, newest first; `status` is comma-separated, null means all. */
    @GET("jobs/")
    suspend fun listJobs(
        @Query("status") status: String? = null,
        @Query("page") page: Int = 1
    ): Response<PaginatedResponse<JobListingResponse>>

    /** Every job of one business (drafts included), newest first. */
    @GET("admin/businesses/{pk}/jobs/")
    suspend fun businessJobs(@Path("pk") pk: Int): Response<List<JobListingResponse>>

    /** A draft created on behalf of the business; the server audits it and notifies the business. */
    @POST("admin/businesses/{pk}/jobs/")
    suspend fun createJobForBusiness(
        @Path("pk") pk: Int,
        @Body request: JobCreateRequest
    ): Response<JobListingResponse>

    /** Publishes only the version the admin confirmed (409 if the terms changed since). */
    @POST("admin/jobs/{id}/publish/")
    suspend fun publishJobForBusiness(
        @Path("id") id: String,
        @Body request: AdminPublishRequest
    ): Response<JobListingResponse>

    /** A business's opportunity's applicants, as the business sees them (the admin acting on its behalf). */
    @GET("admin/jobs/{id}/applications/")
    suspend fun jobApplications(@Path("id") id: String): Response<PaginatedResponse<JobApplicationResponse>>

    /** offer / reject on the business's behalf: its rules, audited, the business told. */
    @PATCH("admin/jobs/{id}/applications/{appId}/")
    suspend fun actOnApplication(
        @Path("id") id: String,
        @Path("appId") appId: String,
        @Body request: ApplicationActionRequest
    ): Response<JobApplicationResponse>

    @GET("disputes/")
    suspend fun listDisputes(
        @Query("category") category: String = "WAGE_DISPUTED"
    ): Response<PaginatedResponse<DisputeResponse>>

    @POST("admin/disputes/{pk}/resolve/")
    suspend fun resolveDispute(
        @Path("pk") pk: String,
        @Body body: DisputeResolveRequest
    ): Response<DisputeResponse>

    @GET("admin/disputes/stale-wages/")
    suspend fun listStaleWages(): Response<List<WageObligationResponse>>

    /** Wages due 3+ days with no payment declared (the business got both reminders). */
    @GET("admin/disputes/unpaid-wages/")
    suspend fun listUnpaidWages(): Response<List<WageObligationResponse>>

    @PATCH("wages/{pk}/admin-phone-resolve/")
    suspend fun phoneResolveWage(
        @Path("pk") pk: String,
        @Body request: AdminPhoneResolveRequest
    ): Response<WageObligationResponse>

    /** «البلاغات»: open first, then newest; status "OPEN" for only the open ones, null for all. */
    @GET("admin/reports/")
    suspend fun listReports(@Query("status") status: String? = null): Response<List<AdminReportResponse>>

    @POST("admin/reports/{id}/resolve/")
    suspend fun resolveReport(
        @Path("id") id: String,
        @Body request: ReportResolveRequest
    ): Response<AdminReportResponse>

    /** «إرسال إشعار»: the latest announcements, newest first. */
    @GET("admin/announcements/")
    suspend fun announcements(): Response<List<AnnouncementRecord>>

    /** With "preview": true only the number of recipients; nothing is sent. */
    @POST("admin/announcements/")
    suspend fun previewAnnouncement(@Body request: AnnouncementRequest): Response<AnnouncementPreview>

    /** 201 {"sent", "unknown_phones"}; 400 {"detail"} when nobody would receive it. */
    @POST("admin/announcements/")
    suspend fun sendAnnouncement(@Body request: AnnouncementRequest): Response<AnnouncementSent>
}
