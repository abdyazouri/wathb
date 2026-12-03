package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.admin.AdminRepository
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.api.AdminReportResponse
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

sealed class AdminReportsUiState {
    object Loading : AdminReportsUiState()
    object Empty : AdminReportsUiState()
    data class Success(val reports: List<AdminReportResponse>) : AdminReportsUiState()
    data class Error(val message: String) : AdminReportsUiState()
}

sealed interface ReportResolveState {
    object Idle : ReportResolveState
    object Loading : ReportResolveState
    object Done : ReportResolveState
    data class Error(val message: String) : ReportResolveState
}

/** The admin's «البلاغات»: «المفتوحة» by default, or «الكل». */
class AdminReportsViewModel : ViewModel() {
    private val repository = AdminRepository()

    private val _uiState = MutableStateFlow<AdminReportsUiState>(AdminReportsUiState.Loading)
    val uiState: StateFlow<AdminReportsUiState> = _uiState

    private val _openOnly = MutableStateFlow(true)
    val openOnly: StateFlow<Boolean> = _openOnly

    private val _resolveState = MutableStateFlow<ReportResolveState>(ReportResolveState.Idle)
    val resolveState: StateFlow<ReportResolveState> = _resolveState

    init { load() }

    fun setOpenOnly(value: Boolean) {
        if (_openOnly.value == value) return
        _openOnly.value = value
        load()
    }

    fun load() {
        viewModelScope.launch {
            _uiState.value = AdminReportsUiState.Loading
            _uiState.value = when (val r = repository.listReports(_openOnly.value)) {
                is AdminResult.Success -> if (r.data.isEmpty()) AdminReportsUiState.Empty else AdminReportsUiState.Success(r.data)
                is AdminResult.Error -> AdminReportsUiState.Error(r.message)
            }
        }
    }

    fun resolve(reportId: String, action: String, note: String) {
        if (_resolveState.value is ReportResolveState.Loading) return
        _resolveState.value = ReportResolveState.Loading
        viewModelScope.launch {
            _resolveState.value = when (val r = repository.resolveReport(reportId, action, note.trim())) {
                is AdminResult.Success -> { load(); ReportResolveState.Done }
                is AdminResult.Error -> ReportResolveState.Error(r.message)
            }
        }
    }

    fun resetResolveState() { _resolveState.value = ReportResolveState.Idle }
}
