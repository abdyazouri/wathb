package com.yawmiyati.app.data.api

import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path

/**
 * The admin's tools under «أدوات الإدارة» that have no screen family of their own (backend reporting/admin_urls.py):
 * «القطاعات».
 */
interface AdminToolsApi {
    // ── «القطاعات» (backend jobs/admin_categories.py) ──

    /** Every sector, in order, with what uses it. */
    @GET("admin/categories/")
    suspend fun categories(): Response<List<CategoryRow>>

    /** A new active sector; the server generates its code. */
    @POST("admin/categories/")
    suspend fun addCategory(@Body body: CategoryBody): Response<CategoryRow>

    /** Edit, stop or reactivate (only the keys sent change). */
    @PATCH("admin/categories/{id}/")
    suspend fun updateCategory(@Path("id") id: Int, @Body body: CategoryBody): Response<CategoryRow>

    /** Only while nothing uses it (409 with the server's sentence: stop it instead). */
    @DELETE("admin/categories/{id}/")
    suspend fun deleteCategory(@Path("id") id: Int): Response<Unit>
}
