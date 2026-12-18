package com.yawmiyati.app.data.admin

import com.yawmiyati.app.data.api.AdminToolsApi
import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.CategoryBody
import com.yawmiyati.app.data.api.NotesRequest
import com.yawmiyati.app.data.api.PayeeWalletRequest
import com.yawmiyati.app.data.api.SmsPreviewRequest
import com.yawmiyati.app.data.api.SmsResendRequest
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** The admin's tools of AdminToolsApi: every request as iOS sends it. */
class AdminToolsRepository(private val api: AdminToolsApi = ApiClient.adminToolsApi) {
    // «القطاعات»
    suspend fun categories() = adminCall { api.categories() }
    suspend fun addCategory(body: CategoryBody) = adminCall { api.addCategory(body) }
    suspend fun updateCategory(id: Int, body: CategoryBody) = adminCall { api.updateCategory(id, body) }
    suspend fun deleteCategory(id: Int) = adminCallNoContent { api.deleteCategory(id) }

    // «أخطاء قراءة الردود»: a blank code lists them all.
    suspend fun appErrors(code: String) = adminCall { api.appErrors(code.trim().ifEmpty { null }) }

    // «المطابقة الأسبوعية»: [week] is any day of it.
    suspend fun reconciliation(week: String) = adminCall { api.reconciliation(week) }

    /** The week's CSV bytes, read off the main thread. */
    suspend fun reconciliationFile(week: String): AdminResult<ByteArray> =
        when (val r = adminCall { api.reconciliationFile(week) }) {
            is AdminResult.Success -> try {
                AdminResult.Success(withContext(Dispatchers.IO) { r.data.use { it.bytes() } })
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                AdminResult.Error(adminNetworkMessage(e))
            }
            is AdminResult.Error -> r
        }

    // «مشاكل دفعات الدعم»: the notes are sent trimmed.
    suspend fun supportPaymentIssues() = adminCall { api.supportPaymentIssues() }
    suspend fun resolveSupportPaymentIssue(id: String, notes: String) =
        adminCall { api.resolveSupportPaymentIssue(id, NotesRequest(notes.trim())) }

    // «الرسائل النصية»
    suspend fun smsSummary() = adminCall { api.smsSummary() }
    suspend fun smsMessages() = adminCall { api.smsMessages() }
    suspend fun sendTestSms() = adminCall { api.sendTestSms() }
    suspend fun previewSms(text: String) = adminCall { api.previewSms(SmsPreviewRequest(text)) }
    suspend fun resendSms(id: Int, confirmUnknown: Boolean) = adminCall { api.resendSms(id, SmsResendRequest(confirmUnknown)) }
    suspend fun connectSmsWebhook() = adminCall { api.connectSmsWebhook() }

    // The wallet of a wage not declared paid yet
    suspend fun payableAssignments(workerId: Int) = adminCall { api.payableAssignments(workerId) }
    suspend fun setPayeeWallet(assignment: String, request: PayeeWalletRequest) =
        adminCall { api.setPayeeWallet(assignment, request) }
}
