package com.yawmiyati.app.data.api

import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path

interface NotificationsApi {
    @GET("notifications/")
    suspend fun list(): Response<PaginatedResponse<NotificationResponse>>

    @PATCH("notifications/{pk}/read/")
    suspend fun markRead(@Path("pk") pk: String): Response<NotificationResponse>

    @POST("notifications/read-all/")
    suspend fun markAllRead(): Response<Unit>

    /** Registers or refreshes this device's push token for the signed-in user. */
    @POST("notifications/devices/")
    suspend fun registerDevice(@Body request: DeviceTokenRequest): Response<Unit>
}

data class DeviceTokenRequest(val token: String, val platform: String)
