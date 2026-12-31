package com.yawmiyati.app.data.api

import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

/** /api/v1/placements/ and the worker's qualification (docs/API.md, «Placements»). Every route is 404 while the server's
 *  PLACEMENTS_ENABLED is off; the app never calls them then (PlacementsGate). */
interface PlacementsApi {
    // ── placements ──
    @GET("placements/placements/")
    suspend fun listPlacements(@Query("programme") programme: Int? = null): Response<List<PlacementResponse>>

    @GET("placements/placements/{id}/")
    suspend fun getPlacement(@Path("id") id: Int): Response<PlacementResponse>

    @POST("placements/placements/")
    suspend fun createPlacement(@Body request: PlacementCreateRequest): Response<PlacementResponse>

    @POST("placements/placements/{id}/publish/")
    suspend fun publishPlacement(@Path("id") id: Int): Response<PlacementResponse>

    @POST("placements/placements/{id}/cancel/")
    suspend fun cancelPlacement(@Path("id") id: Int, @Body request: ReasonRequest): Response<PlacementResponse>

    @POST("placements/placements/{id}/apply/")
    suspend fun apply(@Path("id") id: Int, @Body request: Map<String, String>): Response<PlacementApplicationResponse>

    @GET("placements/placements/{id}/applications/")
    suspend fun applications(@Path("id") id: Int): Response<List<PlacementApplicationResponse>>

    @POST("placements/placements/{id}/applications/{app}/offer/")
    suspend fun offer(@Path("id") id: Int, @Path("app") app: Int): Response<PlacementApplicationResponse>

    @POST("placements/placements/{id}/applications/{app}/reject/")
    suspend fun reject(@Path("id") id: Int, @Path("app") app: Int): Response<PlacementApplicationResponse>

    @POST("placements/placements/{id}/applications/{app}/withdraw/")
    suspend fun withdrawApplication(@Path("id") id: Int, @Path("app") app: Int): Response<PlacementApplicationResponse>

    @GET("placements/placements/{id}/seats/")
    suspend fun placementSeats(@Path("id") id: Int): Response<List<SeatResponse>>

    // ── seats ──
    @GET("placements/seats/")
    suspend fun listSeats(): Response<List<SeatResponse>>

    @GET("placements/seats/{id}/")
    suspend fun getSeat(@Path("id") id: Int): Response<SeatResponse>

    @GET("placements/seats/{id}/days/")
    suspend fun seatDays(@Path("id") id: Int): Response<SeatDaysResponse>

    @POST("placements/seats/{id}/accept/")
    suspend fun acceptSeat(@Path("id") id: Int): Response<SeatResponse>

    @POST("placements/seats/{id}/decline/")
    suspend fun declineSeat(@Path("id") id: Int): Response<PlacementApplicationResponse>

    @POST("placements/seats/{id}/withdraw/")
    suspend fun withdrawSeat(@Path("id") id: Int, @Body request: ReasonRequest): Response<SeatResponse>

    @GET("placements/seats/{id}/absences/")
    suspend fun seatAbsences(@Path("id") id: Int): Response<SeatAbsencesResponse>

    @POST("placements/absences/{id}/excuse/")
    suspend fun excuse(@Path("id") id: Int, @Body request: ExcuseRequest): Response<AbsenceResponse>

    @POST("placements/seats/{id}/termination-requests/")
    suspend fun requestTermination(@Path("id") id: Int, @Body request: ReasonRequest): Response<TerminationRequestResponse>

    // ── period pays ──
    @GET("placements/period-pays/")
    suspend fun periodPays(@Query("seat") seat: Int? = null): Response<List<PeriodPayResponse>>

    @GET("placements/period-pays/{id}/")
    suspend fun periodPay(@Path("id") id: Int): Response<PeriodPayResponse>

    @POST("placements/period-pays/{id}/declare/")
    suspend fun declarePeriod(@Path("id") id: Int, @Body request: DeclarePeriodRequest): Response<PeriodPayResponse>

    @POST("placements/period-pays/{id}/confirm/")
    suspend fun confirmPeriod(@Path("id") id: Int, @Body request: ConfirmPeriodRequest): Response<PeriodPayResponse>

    @POST("placements/period-pays/{id}/report/")
    suspend fun reportPeriod(@Path("id") id: Int, @Body request: ReportPeriodRequest): Response<PeriodPayResponse>

    @POST("placements/period-pays/{id}/settle/")
    suspend fun settlePeriod(@Path("id") id: Int, @Body request: SettlePeriodRequest): Response<PeriodPayResponse>

    @POST("placements/period-pays/{id}/extension/")
    suspend fun requestExtension(@Path("id") id: Int, @Body request: ExtensionRequestBody): Response<ExtensionRequestResponse>

    // ── the worker's qualification ──
    @GET("workers/qualification/")
    suspend fun qualification(): Response<QualificationResponse>

    @PATCH("workers/qualification/")
    suspend fun updateQualification(@Body request: QualificationUpdateRequest): Response<QualificationResponse>

    @POST("workers/qualification/consents/")
    suspend fun consent(@Body request: ConsentBody): Response<QualificationResponse>
}
