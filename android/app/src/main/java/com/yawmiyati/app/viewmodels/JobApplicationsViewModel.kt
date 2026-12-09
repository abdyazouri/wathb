package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.api.JobApplicationResponse
import com.yawmiyati.app.data.api.JobListingResponse
import com.yawmiyati.app.data.jobs.JobRepository
import com.yawmiyati.app.data.jobs.JobResult
import com.yawmiyati.app.data.moderation.ModerationRepository
import com.yawmiyati.app.data.moderation.ModerationResult
import com.yawmiyati.app.data.moderation.ReportRules
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

sealed class ApplicationsUiState {
    object Loading : ApplicationsUiState()
    data class Success(val applications: List<JobApplicationResponse>) : ApplicationsUiState()
    data class Error(val message: String) : ApplicationsUiState()
    object Empty : ApplicationsUiState()
}

sealed class ApplicationActionState {
    object Idle : ApplicationActionState()
    object Loading : ApplicationActionState()
    data class Error(val message: String) : ApplicationActionState()
}

class JobApplicationsViewModel(
    private val repository: JobRepository = JobRepository(),
    private val moderation: ModerationRepository = ModerationRepository()
) : ViewModel() {

    private val _uiState = MutableStateFlow<ApplicationsUiState>(ApplicationsUiState.Loading)
    val uiState: StateFlow<ApplicationsUiState> = _uiState

    private val _actionState = MutableStateFlow<ApplicationActionState>(ApplicationActionState.Idle)
    val actionState: StateFlow<ApplicationActionState> = _actionState

    /** The job itself (for its «مدعومة» label); null until loaded or if it could not be. */
    private val _job = MutableStateFlow<JobListingResponse?>(null)
    val job: StateFlow<JobListingResponse?> = _job

    private var currentJobId: String = ""

    fun loadApplications(jobId: String) {
        currentJobId = jobId
        viewModelScope.launch {
            (repository.getJob(jobId) as? JobResult.Success)?.let { _job.value = it.data }
        }
        viewModelScope.launch {
            _uiState.value = ApplicationsUiState.Loading
            _uiState.value = when (val result = repository.listApplications(jobId)) {
                is JobResult.Success -> if (result.data.isEmpty()) ApplicationsUiState.Empty
                                        else ApplicationsUiState.Success(result.data)
                is JobResult.Error   -> ApplicationsUiState.Error(result.message)
            }
        }
    }

    fun offerApplication(appId: String) = performAction(appId, "offer")
    fun rejectApplication(appId: String) = performAction(appId, "reject")

    private fun performAction(appId: String, action: String) {
        if (_actionState.value is ApplicationActionState.Loading) return
        viewModelScope.launch {
            _actionState.value = ApplicationActionState.Loading
            when (val result = repository.applicationAction(currentJobId, appId, action)) {
                is JobResult.Success -> {
                    _actionState.value = ApplicationActionState.Idle
                    // Replace the updated application in the list without a full reload.
                    val current = _uiState.value
                    if (current is ApplicationsUiState.Success) {
                        val updated = current.applications.map {
                            if (it.id == result.data.id) result.data else it
                        }
                        _uiState.value = ApplicationsUiState.Success(updated)
                    }
                }
                is JobResult.Error -> {
                    _actionState.value = ApplicationActionState.Error(result.message)
                }
            }
        }
    }

    fun resetActionState() {
        _actionState.value = ApplicationActionState.Idle
    }

    private val _reportState = MutableStateFlow<ModerationState>(ModerationState.Idle)
    val reportState: StateFlow<ModerationState> = _reportState

    /** «إبلاغ عن هذا العامل»; with [block] his applications leave the list, so it reloads. */
    fun reportApplicant(appId: String, reason: String, note: String, block: Boolean) {
        if (_reportState.value is ModerationState.Loading) return
        _reportState.value = ModerationState.Loading
        viewModelScope.launch {
            _reportState.value = when (val r = moderation.reportApplicant(appId, reason, note, block)) {
                is ModerationResult.Success -> {
                    if (r.data.blocked && currentJobId.isNotEmpty()) loadApplications(currentJobId)
                    ModerationState.Reported(r.data.detail ?: ReportRules.RECEIVED, r.data.blocked)
                }
                is ModerationResult.Error -> ModerationState.Error(r.message)
            }
        }
    }

    fun resetReportState() { _reportState.value = ModerationState.Idle }
}
