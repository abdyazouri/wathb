package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.admin.AdminRepository
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.api.JobListingResponse
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

sealed class AdminJobsUiState {
    object Loading : AdminJobsUiState()
    data class Success(
        val jobs: List<JobListingResponse>,
        val total: Int,
        val nextPage: Int?,
        val loadingMore: Boolean = false
    ) : AdminJobsUiState()
    data class Error(val message: String) : AdminJobsUiState()
}

/** «فرص العمل»: every business's jobs, filtered by status, 20 per page. */
class AdminJobsViewModel(
    private val repository: AdminRepository = AdminRepository()
) : ViewModel() {

    private val _uiState = MutableStateFlow<AdminJobsUiState>(AdminJobsUiState.Loading)
    val uiState: StateFlow<AdminJobsUiState> = _uiState

    private val _filter = MutableStateFlow(AdminJobFilter.ACTIVE)
    val filter: StateFlow<AdminJobFilter> = _filter

    fun setFilter(filter: AdminJobFilter) {
        _filter.value = filter
        load()
    }

    fun load() {
        val filter = _filter.value
        viewModelScope.launch {
            _uiState.value = AdminJobsUiState.Loading
            _uiState.value = when (val r = repository.listJobs(filter.query, 1)) {
                is AdminResult.Success -> AdminJobsUiState.Success(
                    r.data.results, r.data.count, if (r.data.next == null) null else 2
                )
                is AdminResult.Error -> AdminJobsUiState.Error(r.message)
            }
        }
    }

    fun loadMore() {
        val current = _uiState.value as? AdminJobsUiState.Success ?: return
        val page = current.nextPage ?: return
        if (current.loadingMore) return
        val filter = _filter.value
        _uiState.value = current.copy(loadingMore = true)
        viewModelScope.launch {
            _uiState.value = when (val r = repository.listJobs(filter.query, page)) {
                is AdminResult.Success -> current.copy(
                    jobs = current.jobs + r.data.results,
                    nextPage = if (r.data.next == null) null else page + 1,
                    loadingMore = false
                )
                is AdminResult.Error -> current.copy(loadingMore = false)
            }
        }
    }
}

sealed class AdminJobActionState {
    object Idle : AdminJobActionState()
    object Loading : AdminJobActionState()
    data class Done(val message: String) : AdminJobActionState()
    data class Error(val message: String) : AdminJobActionState()
}

/** One business's jobs, and the actions on its behalf: add a draft, publish a confirmed draft. */
class AdminJobActionsViewModel(
    private val repository: AdminRepository = AdminRepository()
) : ViewModel() {

    private val _businessJobs = MutableStateFlow<List<JobListingResponse>?>(null)
    val businessJobs: StateFlow<List<JobListingResponse>?> = _businessJobs

    private val _jobsError = MutableStateFlow<String?>(null)
    val jobsError: StateFlow<String?> = _jobsError

    private val _actionState = MutableStateFlow<AdminJobActionState>(AdminJobActionState.Idle)
    val actionState: StateFlow<AdminJobActionState> = _actionState

    private var loadedFor: Int? = null

    fun loadBusinessJobs(businessId: Int) {
        if (loadedFor != businessId) { _businessJobs.value = null; loadedFor = businessId }
        viewModelScope.launch {
            when (val r = repository.businessJobs(businessId)) {
                is AdminResult.Success -> { _businessJobs.value = r.data; _jobsError.value = null }
                is AdminResult.Error -> if (_businessJobs.value == null) _jobsError.value = r.message
            }
        }
    }

    fun createJob(businessId: Int, input: JobFormInput) {
        input.dateError()?.let { _actionState.value = AdminJobActionState.Error(it); return }
        if (_actionState.value is AdminJobActionState.Loading) return
        viewModelScope.launch {
            _actionState.value = AdminJobActionState.Loading
            _actionState.value = when (val r = repository.createJobForBusiness(businessId, input.toRequest())) {
                is AdminResult.Success -> AdminJobActionState.Done("حُفظت فرصة العمل مسودة وأُبلغت المنشأة")
                is AdminResult.Error -> AdminJobActionState.Error(r.message)
            }
        }
    }

    fun publish(job: JobListingResponse, reason: String) {
        if (_actionState.value is AdminJobActionState.Loading) return
        viewModelScope.launch {
            _actionState.value = AdminJobActionState.Loading
            _actionState.value = when (val r = repository.publishJobForBusiness(job.id, job.version, reason.trim())) {
                is AdminResult.Success -> AdminJobActionState.Done("نُشرت فرصة العمل وأُبلغت المنشأة")
                is AdminResult.Error -> AdminJobActionState.Error(r.message)
            }
        }
    }

    fun resetAction() { _actionState.value = AdminJobActionState.Idle }
}
