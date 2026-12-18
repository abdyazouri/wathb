package com.yawmiyati.app.data.api

import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

/**
 * The admin's tools under «أدوات الإدارة» that have no screen family of their own (backend reporting/admin_urls.py):
 * «القطاعات», «أخطاء قراءة الردود», «المطابقة الأسبوعية».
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

    // ── «أخطاء قراءة الردود» (backend audit/client_errors.py) ──

    /** The latest 200, newest first; [code] (part of one is enough) narrows them. */
    @GET("admin/app-errors/")
    suspend fun appErrors(@Query("code") code: String? = null): Response<List<AppErrorRow>>

    // ── «المطابقة الأسبوعية» (backend reporting/reconciliation.py) ──

    /** [week]: any day of it (YYYY-MM-DD); the week runs Saturday to Friday. */
    @GET("admin/reconciliation/")
    suspend fun reconciliation(@Query("week") week: String): Response<ReconciliationReport>

    /** The same week as CSV (no worker names or phones); the download is audited. */
    @GET("admin/reconciliation/export/")
    suspend fun reconciliationFile(@Query("week") week: String): Response<ResponseBody>
}
