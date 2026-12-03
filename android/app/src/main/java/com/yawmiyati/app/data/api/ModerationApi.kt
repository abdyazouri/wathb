package com.yawmiyati.app.data.api

import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

/** Reports and blocks (Google Play user-generated content). */
interface ModerationApi {
    @POST("moderation/reports/")
    suspend fun report(@Body request: ReportRequest): Response<ReportResponse>

    @GET("moderation/blocks/")
    suspend fun listBlocks(): Response<List<BlockResponse>>

    /** A worker blocks the business of this job: 201 new, 200 already blocked. */
    @POST("moderation/blocks/")
    suspend fun blockJobBusiness(@Body request: BlockJobRequest): Response<BlockResponse>

    @DELETE("moderation/blocks/{id}/")
    suspend fun unblock(@Path("id") id: String): Response<Unit>
}
