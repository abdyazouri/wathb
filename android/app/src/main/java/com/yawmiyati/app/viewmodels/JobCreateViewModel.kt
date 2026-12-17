package com.yawmiyati.app.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.api.JobCreateRequest
import com.yawmiyati.app.data.api.JobListingResponse
import com.yawmiyati.app.data.jobs.JobRepository
import com.yawmiyati.app.data.jobs.JobResult
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

sealed class JobCreateUiState {
    object Idle : JobCreateUiState()
    object Loading : JobCreateUiState()
    data class Success(val job: JobListingResponse) : JobCreateUiState()
    data class Error(val message: String) : JobCreateUiState()
}

/** What the job form collects; shared by the business («نشر فرصة عمل جديدة») and the admin (on behalf). */
data class JobFormInput(
    val title: String,
    val description: String,
    val locationAddress: String,
    val locationCity: String,
    val workDate: String,       // YYYY-MM-DD
    val startTime: String,      // HH:MM
    val endTime: String,        // HH:MM
    val numWorkers: Int,
    val wageAmountIls: Long,    // in full ILS — converted to agorot (×100) here
    val wageBasis: String,
    val category: String? = null,
) {
    /** No past dates (Gaza time): the server refuses them too. */
    fun dateError(today: java.time.LocalDate = JobDates.today()): String? =
        runCatching { java.time.LocalDate.parse(workDate.trim()) }.getOrNull()
            ?.takeIf { it.isBefore(today) }?.let { JobDates.PAST }

    fun toRequest() = JobCreateRequest(
        title = title.trim(),
        description = description.trim(),
        locationAddress = locationAddress.trim(),
        locationCity = locationCity.trim(),
        workDate = workDate.trim(),
        startTime = startTime.trim(),
        endTime = endTime.trim(),
        numWorkersNeeded = numWorkers,
        wageAmount = wageAmountIls * 100,   // store in minor units
        wageBasis = wageBasis,
        category = category?.takeIf { it.isNotBlank() },
    )
}

object JobDates {
    const val PAST = "لا يمكن أن يكون تاريخ العمل في الماضي. اختر اليوم أو يومًا بعده."
    private val GAZA: java.time.ZoneId = java.time.ZoneId.of("Asia/Gaza")

    fun today(): java.time.LocalDate = java.time.LocalDate.now(GAZA)

    /** The calendar's days (UTC midnights) from today in Gaza on. */
    fun selectable(utcMillis: Long, today: java.time.LocalDate = today()): Boolean =
        !java.time.Instant.ofEpochMilli(utcMillis).atZone(java.time.ZoneOffset.UTC).toLocalDate().isBefore(today)
}

class JobCreateViewModel(
    private val repository: JobRepository = JobRepository()
) : ViewModel() {

    private val _uiState = MutableStateFlow<JobCreateUiState>(JobCreateUiState.Idle)
    val uiState: StateFlow<JobCreateUiState> = _uiState

    fun createJob(input: JobFormInput) {
        input.dateError()?.let { _uiState.value = JobCreateUiState.Error(it); return }
        viewModelScope.launch {
            _uiState.value = JobCreateUiState.Loading
            _uiState.value = when (val result = repository.createJob(input.toRequest())) {
                is JobResult.Success -> JobCreateUiState.Success(result.data)
                is JobResult.Error   -> JobCreateUiState.Error(result.message)
            }
        }
    }

    fun reset() { _uiState.value = JobCreateUiState.Idle }
}
