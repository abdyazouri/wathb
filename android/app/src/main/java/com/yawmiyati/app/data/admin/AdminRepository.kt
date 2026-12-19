package com.yawmiyati.app.data.admin

import com.yawmiyati.app.data.api.AdminBusinessProfile
import com.yawmiyati.app.data.api.AdminPhoneResolveRequest
import com.yawmiyati.app.data.api.AdminReportResponse
import com.yawmiyati.app.data.api.AdminVerifyRequest
import com.yawmiyati.app.data.api.AdminWorkerActionRequest
import com.yawmiyati.app.data.api.AdminWorkerProfile
import com.yawmiyati.app.data.api.AnnouncementPreview
import com.yawmiyati.app.data.api.AnnouncementRecord
import com.yawmiyati.app.data.api.AnnouncementRequest
import com.yawmiyati.app.data.api.AnnouncementSent
import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.ApiErrors
import com.yawmiyati.app.data.api.ApplicationActionRequest
import com.yawmiyati.app.data.api.JobApplicationResponse
import com.yawmiyati.app.data.api.AdminPublishRequest
import com.yawmiyati.app.data.api.JobCreateRequest
import com.yawmiyati.app.data.api.JobListingResponse
import com.yawmiyati.app.data.api.PaginatedResponse
import com.yawmiyati.app.data.api.ReportResolveRequest
import com.yawmiyati.app.data.api.WageObligationResponse

sealed class AdminResult<out T> {
    data class Success<T>(val data: T) : AdminResult<T>()
    /** [body]: the server's error JSON as sent (per-field errors, locked fields), when there was one. */
    data class Error(val message: String, val isAuth: Boolean = false, val body: String? = null) : AdminResult<Nothing>()
}

class AdminRepository {
    private val api = ApiClient.adminApi

    suspend fun listBusinesses(statusFilter: String? = null): AdminResult<List<AdminBusinessProfile>> {
        return try {
            val response = api.listBusinesses(status = statusFilter)
            if (response.isSuccessful) {
                AdminResult.Success(response.body()?.results ?: emptyList())
            } else {
                val isAuth = response.code() == 401 || response.code() == 403
                AdminResult.Error(parseError(response.errorBody()?.string()), isAuth)
            }
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun resetBusinessPassword(pk: Int): AdminResult<String> = resetPassword { api.resetBusinessPassword(pk) }

    suspend fun resetWorkerPassword(pk: Int): AdminResult<String> = resetPassword { api.resetWorkerPassword(pk) }

    private suspend fun resetPassword(
        call: suspend () -> retrofit2.Response<com.yawmiyati.app.data.api.TemporaryPasswordResponse>
    ): AdminResult<String> = try {
        val response = call()
        when {
            response.isSuccessful -> AdminResult.Success(response.body()!!.temporaryPassword)
            response.code() == 403 -> AdminResult.Error("ليس لديك صلاحية إدارية")
            else -> AdminResult.Error(parseError(response.errorBody()?.string()), response.code() == 401)
        }
    } catch (e: Exception) {
        AdminResult.Error(networkMessage(e))
    }

    suspend fun verifyBusiness(pk: Int, action: String, reason: String = ""): AdminResult<AdminBusinessProfile> {
        return try {
            val response = api.verifyBusiness(pk, AdminVerifyRequest(action, reason))
            if (response.isSuccessful) {
                AdminResult.Success(response.body()!!)
            } else {
                val code = response.code()
                val msg = when (code) {
                    400 -> parseError(response.errorBody()?.string())
                    403 -> "ليس لديك صلاحية إدارية"
                    404 -> "لم يتم العثور على الحساب"
                    else -> parseError(response.errorBody()?.string())
                }
                AdminResult.Error(msg, code == 401)
            }
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun listJobs(status: String?, page: Int): AdminResult<PaginatedResponse<JobListingResponse>> {
        return try {
            val response = api.listJobs(status = status, page = page)
            if (response.isSuccessful) AdminResult.Success(response.body()!!)
            else AdminResult.Error(parseError(response.errorBody()?.string()), response.code() == 401)
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun businessJobs(businessId: Int): AdminResult<List<JobListingResponse>> {
        return try {
            val response = api.businessJobs(businessId)
            if (response.isSuccessful) AdminResult.Success(response.body() ?: emptyList())
            else AdminResult.Error(parseError(response.errorBody()?.string()), response.code() == 401)
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun createJobForBusiness(businessId: Int, request: JobCreateRequest): AdminResult<JobListingResponse> {
        return try {
            val response = api.createJobForBusiness(businessId, request)
            if (response.isSuccessful) AdminResult.Success(response.body()!!)
            else {
                val code = response.code()
                val msg = if (code == 403) "المنشأة غير موافق عليها أو موقوفة، أو ليس لديك صلاحية إدارية"
                          else parseError(response.errorBody()?.string())
                AdminResult.Error(msg, code == 401)
            }
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun jobApplications(jobId: String): AdminResult<List<JobApplicationResponse>> = try {
        val response = api.jobApplications(jobId)
        if (response.isSuccessful) AdminResult.Success(response.body()!!.results)
        else AdminResult.Error(parseError(response.errorBody()?.string()), response.code() == 401)
    } catch (e: Exception) {
        AdminResult.Error(networkMessage(e))
    }

    suspend fun actOnApplication(jobId: String, appId: String, action: String): AdminResult<JobApplicationResponse> = try {
        val response = api.actOnApplication(jobId, appId, ApplicationActionRequest(action))
        if (response.isSuccessful) AdminResult.Success(response.body()!!)
        else AdminResult.Error(parseError(response.errorBody()?.string()), response.code() == 401)
    } catch (e: Exception) {
        AdminResult.Error(networkMessage(e))
    }

    suspend fun publishJobForBusiness(jobId: String, version: Int, reason: String): AdminResult<JobListingResponse> {
        return try {
            val response = api.publishJobForBusiness(jobId, AdminPublishRequest(version, reason))
            if (response.isSuccessful) AdminResult.Success(response.body()!!)
            else {
                val code = response.code()
                val msg = when (code) {
                    409 -> "تغيّرت شروط فرصة العمل بعد فتح هذه الشاشة. ارجع وأعد فتحها لمراجعة الشروط الجديدة."
                    403 -> "ليس لديك صلاحية إدارية"
                    else -> parseError(response.errorBody()?.string())
                }
                AdminResult.Error(msg, code == 401)
            }
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun listWorkers(isVerified: Boolean? = null, search: String? = null): AdminResult<List<AdminWorkerProfile>> {
        return try {
            val response = api.listWorkers(isVerified = isVerified, search = search?.takeIf { it.isNotBlank() })
            if (response.isSuccessful) {
                AdminResult.Success(response.body()?.results ?: emptyList())
            } else {
                AdminResult.Error(parseError(response.errorBody()?.string()), response.code() == 401)
            }
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun verifyWorker(pk: Int, action: String): AdminResult<AdminWorkerProfile> {
        return try {
            val response = api.verifyWorker(pk, AdminWorkerActionRequest(action))
            if (response.isSuccessful) {
                AdminResult.Success(response.body()!!)
            } else {
                val code = response.code()
                val msg = when (code) {
                    400 -> parseError(response.errorBody()?.string())
                    403 -> "ليس لديك صلاحية إدارية"
                    404 -> "لم يتم العثور على الحساب"
                    else -> parseError(response.errorBody()?.string())
                }
                AdminResult.Error(msg, code == 401)
            }
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun listUnpaidWages(): AdminResult<List<WageObligationResponse>> {
        return try {
            val response = api.listUnpaidWages()
            if (response.isSuccessful) AdminResult.Success(response.body() ?: emptyList())
            else AdminResult.Error(parseError(response.errorBody()?.string()), response.code() == 401)
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun listStaleWages(): AdminResult<List<WageObligationResponse>> {
        return try {
            val response = api.listStaleWages()
            if (response.isSuccessful) AdminResult.Success(response.body() ?: emptyList())
            else AdminResult.Error(parseError(response.errorBody()?.string()), response.code() == 401)
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun phoneResolveWage(obligationId: String, action: String, notes: String): AdminResult<WageObligationResponse> {
        return try {
            val response = api.phoneResolveWage(obligationId, AdminPhoneResolveRequest(action, notes))
            if (response.isSuccessful) AdminResult.Success(response.body()!!)
            else AdminResult.Error(parseError(response.errorBody()?.string()), response.code() == 401)
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun listReports(openOnly: Boolean): AdminResult<List<AdminReportResponse>> {
        return try {
            val response = api.listReports(status = if (openOnly) "OPEN" else null)
            if (response.isSuccessful) AdminResult.Success(response.body() ?: emptyList())
            else AdminResult.Error(parseError(response.errorBody()?.string()), response.code() == 401)
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    suspend fun resolveReport(id: String, action: String, note: String): AdminResult<AdminReportResponse> {
        return try {
            val response = api.resolveReport(id, ReportResolveRequest(action, note))
            if (response.isSuccessful) AdminResult.Success(response.body()!!)
            else {
                val code = response.code()
                val msg = if (code == 403) "ليس لديك صلاحية إدارية" else parseError(response.errorBody()?.string())
                AdminResult.Error(msg, code == 401)
            }
        } catch (e: Exception) {
            AdminResult.Error(networkMessage(e))
        }
    }

    private fun parseError(body: String?): String = ApiErrors.message(body)

    private fun networkMessage(e: Exception): String = adminNetworkMessage(e)

    /** «إرسال إشعار»: the latest announcements, newest first. */
    suspend fun announcements(): AdminResult<List<AnnouncementRecord>> = adminCall { api.announcements() }

    /** How many would receive it (and the numbers that match no account), without sending. */
    suspend fun previewAnnouncement(request: AnnouncementRequest): AdminResult<AnnouncementPreview> =
        adminCall { api.previewAnnouncement(request.copy(preview = true)) }

    suspend fun sendAnnouncement(request: AnnouncementRequest): AdminResult<AnnouncementSent> =
        adminCall { api.sendAnnouncement(request.copy(preview = false)) }
}

/** The message under an exception on the admin screens (an unreadable answer shows its key path). */
internal fun adminNetworkMessage(e: Exception): String = when {
    // An answer that could not be read: the exact path under the message (admin screens).
    com.yawmiyati.app.data.api.DecodingErrors.adminMessage(e) != null ->
        com.yawmiyati.app.data.api.DecodingErrors.adminMessage(e)!!
    e is java.net.SocketTimeoutException -> "انتهت مهلة الاتصال بالخادم"
    e.message?.contains("Unable to resolve host") == true ||
        e.message?.contains("Failed to connect") == true -> "تعذّر الاتصال بالخادم"
    else -> e.localizedMessage ?: "خطأ في الشبكة"
}

/** One admin request: its body, or the server's message ("detail"); 403 is «ليس لديك صلاحية إدارية». */
internal suspend fun <T> adminCall(request: suspend () -> retrofit2.Response<T>): AdminResult<T> = try {
    val response = request()
    val body = response.body()
    when {
        response.isSuccessful && body != null -> AdminResult.Success(body)
        response.code() == 403 -> AdminResult.Error("ليس لديك صلاحية إدارية")
        else -> {
            val error = response.errorBody()?.string()
            AdminResult.Error(ApiErrors.message(error), response.code() == 401, error)
        }
    }
} catch (e: kotlinx.coroutines.CancellationException) {
    throw e
} catch (e: Exception) {
    AdminResult.Error(adminNetworkMessage(e))
}

/** An admin request answered with no body (204, as a deletion): Unit, or the error as [adminCall] gives it. */
internal suspend fun adminCallNoContent(request: suspend () -> retrofit2.Response<Unit>): AdminResult<Unit> = try {
    val response = request()
    when {
        response.isSuccessful -> AdminResult.Success(Unit)
        response.code() == 403 -> AdminResult.Error("ليس لديك صلاحية إدارية")
        else -> {
            val error = response.errorBody()?.string()
            AdminResult.Error(ApiErrors.message(error), response.code() == 401, error)
        }
    }
} catch (e: kotlinx.coroutines.CancellationException) {
    throw e
} catch (e: Exception) {
    AdminResult.Error(adminNetworkMessage(e))
}
