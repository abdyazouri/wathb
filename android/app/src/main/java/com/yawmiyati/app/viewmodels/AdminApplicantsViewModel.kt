package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.admin.AdminRepository
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.api.JobApplicationResponse
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

/** What the admin can do on an application for the business, the same as the business: offer or reject a pending
 *  one, withdraw an offer. */
object ApplicantActions {
    fun forStatus(status: String): List<String> = when (status) {
        "PENDING" -> listOf("offer", "reject")
        "OFFERED" -> listOf("reject")
        else -> emptyList()
    }

    fun label(action: String, status: String): String = when {
        action == "offer" -> "عرض فرصة العمل"
        status == "OFFERED" -> "سحب العرض"
        else -> "رفض"
    }

    fun done(action: String): String =
        if (action == "offer") "أُرسل العرض للعامل، وأُبلغت المنشأة" else "رُفض الطلب، وأُبلغت المنشأة"
}

sealed interface AdminApplicantsState {
    data object Loading : AdminApplicantsState
    data class Success(val applicants: List<JobApplicationResponse>) : AdminApplicantsState
    data class Error(val message: String) : AdminApplicantsState
}

/** The admin acts for a business on its opportunity's applicants (backend AdminApplicationActionView). */
class AdminApplicantsViewModel(private val repository: AdminRepository = AdminRepository()) : ViewModel() {
    private val _state = MutableStateFlow<AdminApplicantsState>(AdminApplicantsState.Loading)
    val state: StateFlow<AdminApplicantsState> = _state
    private val _message = MutableStateFlow<String?>(null)
    val message: StateFlow<String?> = _message
    private val _busy = MutableStateFlow(false)
    val busy: StateFlow<Boolean> = _busy

    fun load(jobId: String) {
        viewModelScope.launch {
            when (val r = repository.jobApplications(jobId)) {
                is AdminResult.Success -> _state.value = AdminApplicantsState.Success(r.data)
                is AdminResult.Error -> if (_state.value is AdminApplicantsState.Success) _message.value = r.message
                    else _state.value = AdminApplicantsState.Error(r.message)
            }
        }
    }

    fun act(jobId: String, appId: String, action: String) {
        if (_busy.value) return
        _busy.value = true
        viewModelScope.launch {
            try {
                when (val r = repository.actOnApplication(jobId, appId, action)) {
                    is AdminResult.Success -> { _message.value = ApplicantActions.done(action); load(jobId) }
                    is AdminResult.Error -> _message.value = r.message
                }
            } finally { _busy.value = false }
        }
    }

    fun messageShown() { _message.value = null }
}
