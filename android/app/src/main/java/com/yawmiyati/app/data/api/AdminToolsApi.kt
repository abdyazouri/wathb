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
 * «القطاعات», «أخطاء قراءة الردود», «المطابقة الأسبوعية», «مشاكل دفعات الدعم», «الرسائل النصية», and the wallet of a
 * worker's wage.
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

    // ── «مشاكل دفعات الدعم» (backend programmes/api.py) ──

    /** The support payments a business said it did not receive, open and closed. */
    @GET("admin/support-payments/")
    suspend fun supportPaymentIssues(): Response<List<SupportPaymentIssue>>

    /** Closes a report (400 without notes, 409 once closed); the payment itself does not change. */
    @POST("admin/support-payments/{id}/resolve/")
    suspend fun resolveSupportPaymentIssue(@Path("id") id: String, @Body body: NotesRequest): Response<SupportPaymentIssueResolved>

    // ── «الرسائل النصية»: SMS through HotSMS (backend sms/admin_api.py). The webhook URL and its key never reach the app ──

    /** Sending on or off (and why), the HotSMS account read now, the counts of the last 7 days. */
    @GET("admin/sms/summary/")
    suspend fun smsSummary(): Response<SmsSummary>

    /** The last 50 messages, newest first. */
    @GET("admin/sms/messages/")
    suspend fun smsMessages(): Response<List<SmsMessageInfo>>

    /** A fixed short text to the signed-in admin's own registered phone, sent now (one a minute). */
    @POST("admin/sms/test/")
    suspend fun sendTestSms(): Response<SmsTestResult>

    /** HotSMS's summary for a text (segments, cost, can_send): nothing is sent or charged. */
    @POST("admin/sms/preview/")
    suspend fun previewSms(@Body body: SmsPreviewRequest): Response<SmsPreview>

    /** «إعادة الإرسال» for a FAILED or UNKNOWN message: a new message linked to the old one (UNKNOWN needs confirm_unknown). */
    @POST("admin/sms/messages/{id}/resend/")
    suspend fun resendSms(@Path("id") id: Int, @Body body: SmsResendRequest): Response<SmsMessageInfo>

    /** The server builds the URL from its own settings, saves it at HotSMS and asks for a test report. */
    @POST("admin/sms/webhook/connect/")
    suspend fun connectSmsWebhook(): Response<SmsConnectResult>

    // ── The wallet of a wage not declared paid yet (backend accounts/wage_wallet_api.py) ──

    /** «العمال» ← «محفظة الأجر»: the worker's accepted assignments whose wage is not declared paid yet, newest first. */
    @GET("admin/workers/{id}/payable-assignments/")
    suspend fun payableAssignments(@Path("id") workerId: Int): Response<List<PayableAssignment>>

    /** The wallet frozen on one assignment, before its wage is declared paid; the business is told. */
    @POST("admin/assignments/{id}/payee-wallet/")
    suspend fun setPayeeWallet(@Path("id") assignment: String, @Body body: PayeeWalletRequest): Response<PayeeWalletResult>
}
