package com.yawmiyati.app.viewmodels

import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.api.ReconciliationReport
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import java.time.LocalDate

/**
 * «المطابقة الأسبوعية»: one week at a time (any day of it; this week first), «السابق» and «التالي», and its CSV. As iOS,
 * the week shown stays until the next one has loaded.
 */
class AdminReconciliationViewModel(
    private val repository: AdminToolsRepository = AdminToolsRepository(),
    today: LocalDate = LocalDate.now(),
) : AdminLoadViewModel<ReconciliationReport>() {
    private val _week = MutableStateFlow(today)
    val week: StateFlow<LocalDate> = _week
    private val _downloading = MutableStateFlow(false)
    val downloading: StateFlow<Boolean> = _downloading

    override suspend fun fetch() = repository.reconciliation(_week.value.toString())

    private var weekLoad: Job? = null

    /** -1 the week before, +1 the week after; a week still loading is dropped for the new one (iOS .task(id:)). */
    fun move(weeks: Long) {
        _week.value = _week.value.plusWeeks(weeks)
        weekLoad?.cancel()
        weekLoad = viewModelScope.launch { reload() }
    }

    /** The CSV bytes, or null (the error is a snackbar). */
    suspend fun download(): ByteArray? {
        if (_downloading.value) return null
        _downloading.value = true
        try {
            return when (val r = repository.reconciliationFile(_week.value.toString())) {
                is AdminResult.Success -> r.data
                is AdminResult.Error -> { toast(r.message); null }
            }
        } finally {
            _downloading.value = false
        }
    }

    fun failed(message: String) = toast(message)
}
