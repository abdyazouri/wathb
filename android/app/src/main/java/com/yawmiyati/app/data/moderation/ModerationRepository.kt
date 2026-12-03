package com.yawmiyati.app.data.moderation

import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.ApiErrors
import com.yawmiyati.app.data.api.BlockJobRequest
import com.yawmiyati.app.data.api.BlockResponse
import com.yawmiyati.app.data.api.ReportRequest
import com.yawmiyati.app.data.api.ReportResponse
import retrofit2.Response

sealed class ModerationResult<out T> {
    data class Success<T>(val data: T) : ModerationResult<T>()
    data class Error(val message: String, val isAuth: Boolean = false) : ModerationResult<Nothing>()
}

class ModerationRepository {
    private val api = ApiClient.moderationApi

    suspend fun reportJob(jobId: String, reason: String, note: String): ModerationResult<ReportResponse> =
        call { api.report(ReportRequest(job = jobId, reason = reason, note = note.trim())) }

    suspend fun reportApplicant(
        applicationId: String, reason: String, note: String, block: Boolean
    ): ModerationResult<ReportResponse> =
        call { api.report(ReportRequest(application = applicationId, reason = reason, note = note.trim(), block = block)) }

    suspend fun blockJobBusiness(jobId: String): ModerationResult<BlockResponse> =
        call { api.blockJobBusiness(BlockJobRequest(jobId)) }

    suspend fun listBlocks(): ModerationResult<List<BlockResponse>> = call { api.listBlocks() }

    suspend fun unblock(blockId: String): ModerationResult<Unit> {
        return try {
            val response = api.unblock(blockId)
            if (response.isSuccessful) ModerationResult.Success(Unit)
            else ModerationResult.Error(ApiErrors.message(response.errorBody()?.string()), response.code() == 401)
        } catch (e: Exception) {
            ModerationResult.Error(networkMessage(e))
        }
    }

    private suspend fun <T> call(request: suspend () -> Response<T>): ModerationResult<T> {
        return try {
            val response = request()
            val body = response.body()
            if (response.isSuccessful && body != null) ModerationResult.Success(body)
            else ModerationResult.Error(ApiErrors.message(response.errorBody()?.string()), response.code() == 401)
        } catch (e: Exception) {
            ModerationResult.Error(networkMessage(e))
        }
    }

    private fun networkMessage(e: Exception): String = when {
        e is java.net.SocketTimeoutException -> "انتهت مهلة الاتصال بالخادم"
        e.message?.contains("Unable to resolve host") == true ||
            e.message?.contains("Failed to connect") == true -> "تعذّر الاتصال بالخادم"
        else -> e.localizedMessage ?: "خطأ في الشبكة"
    }
}
