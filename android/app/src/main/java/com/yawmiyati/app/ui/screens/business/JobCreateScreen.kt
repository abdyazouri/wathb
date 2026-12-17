package com.yawmiyati.app.ui.screens.business

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.filled.Schedule
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.viewmodels.JobCreateUiState
import com.yawmiyati.app.viewmodels.JobFormInput
import com.yawmiyati.app.viewmodels.JobCreateViewModel
import java.util.Calendar
import java.util.TimeZone
import com.yawmiyati.app.ui.components.ArabicDigitsPicker
import com.yawmiyati.app.ui.components.ArabicDigitsTransformation
import com.yawmiyati.app.ui.utils.digitsOnly
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.formatArabicTime
import com.yawmiyati.app.ui.utils.isoDate
import com.yawmiyati.app.ui.utils.isoTime

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun JobCreateScreen(
    onJobCreated: () -> Unit,
    onBack: () -> Unit,
    viewModel: JobCreateViewModel = viewModel()
) {
    val uiState by viewModel.uiState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }

    LaunchedEffect(uiState) {
        when (val s = uiState) {
            is JobCreateUiState.Success -> {
                viewModel.reset()
                onJobCreated()
            }
            is JobCreateUiState.Error -> {
                snackbarHostState.showSnackbar(s.message)
                viewModel.reset()
            }
            else -> {}
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("نشر فرصة عمل جديدة") },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع")
                    }
                }
            )
        },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { padding ->
        JobForm(
            submitLabel = "نشر فرصة العمل",
            isLoading = uiState is JobCreateUiState.Loading,
            onSubmit = { viewModel.createJob(it) },
            // consumeWindowInsets: the bar insets are in [padding]; imePadding then adds only the rest.
            modifier = Modifier.padding(padding).consumeWindowInsets(padding)
        )
    }
}

/**
 * The job form a business fills in. Payment is always Jawwal Pay, set by the server — nothing to choose.
 * Shared by «نشر فرصة عمل جديدة» (the business) and «إضافة فرصة عمل نيابة عن المنشأة» (an admin).
 */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun JobForm(
    submitLabel: String,
    isLoading: Boolean,
    onSubmit: (JobFormInput) -> Unit,
    modifier: Modifier = Modifier,
    footnote: String = "يُدفع الأجر عبر Jawwal Pay يوم العمل نفسه.",
    /** An admin acting for a business: the sector list marks that business's own as the default. */
    businessId: Int? = null,
) {
    // The sectors come from the server; the form starts on the business's own (without them the server picks it).
    var sectors by remember { mutableStateOf<List<com.yawmiyati.app.data.api.SectorResponse>>(emptyList()) }
    var sector by remember { mutableStateOf("") }
    LaunchedEffect(businessId) {
        runCatching { com.yawmiyati.app.data.api.ApiClient.jobsApi.sectors(businessId).body() }.getOrNull()?.let { list ->
            sectors = list
            if (sector.isBlank()) sector = list.firstOrNull { it.default }?.value.orEmpty()
        }
    }
    var title by remember { mutableStateOf("") }
    var description by remember { mutableStateOf("") }
    var locationAddress by remember { mutableStateOf("") }
    var locationCity by remember { mutableStateOf("") }
    var workDate by remember { mutableStateOf("") }
    var startTime by remember { mutableStateOf("") }
    var endTime by remember { mutableStateOf("") }

    var showDatePicker by remember { mutableStateOf(false) }
    var showStartTimePicker by remember { mutableStateOf(false) }
    var showEndTimePicker by remember { mutableStateOf(false) }
    // No past days in the calendar (Gaza time); the server refuses them too.
    val datePickerState = rememberDatePickerState(selectableDates = object : androidx.compose.material3.SelectableDates {
        override fun isSelectableDate(utcTimeMillis: Long) = com.yawmiyati.app.viewmodels.JobDates.selectable(utcTimeMillis)
        override fun isSelectableYear(year: Int) = year >= com.yawmiyati.app.viewmodels.JobDates.today().year
    })
    val startTimeState = rememberTimePickerState(is24Hour = false)
    val endTimeState = rememberTimePickerState(is24Hour = false)
    var numWorkers by remember { mutableStateOf("1") }
    var wageAmount by remember { mutableStateOf("") }
    var wageBasis by remember { mutableStateOf("PER_DAY") }


    Column(
        modifier = modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp)
            .imePadding()
            .verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        Spacer(Modifier.height(4.dp))

        OutlinedTextField(
            value = title, onValueChange = { title = it },
            label = { Text("عنوان فرصة العمل") }, singleLine = true,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
            modifier = Modifier.fillMaxWidth()
        )
        OutlinedTextField(
            value = description, onValueChange = { description = it },
            label = { Text("وصف فرصة العمل") }, minLines = 2, maxLines = 4,
            modifier = Modifier.fillMaxWidth()
        )
        OutlinedTextField(
            value = locationCity, onValueChange = { locationCity = it },
            label = { Text("المدينة") }, singleLine = true,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
            modifier = Modifier.fillMaxWidth()
        )
        OutlinedTextField(
            value = locationAddress, onValueChange = { locationAddress = it },
            label = { Text("العنوان التفصيلي") }, singleLine = true,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
            modifier = Modifier.fillMaxWidth()
        )
        OutlinedTextField(
            value = if (workDate.isBlank()) "" else formatArabicDate(workDate),
            onValueChange = {},
            label = { Text("تاريخ العمل") },
            readOnly = true,
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
            trailingIcon = {
                IconButton(onClick = { showDatePicker = true }) {
                    Icon(Icons.Filled.DateRange, contentDescription = "اختر التاريخ")
                }
            }
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(
                value = if (startTime.isBlank()) "" else formatArabicTime(startTime),
                onValueChange = {},
                label = { Text("وقت البداية") },
                readOnly = true,
                singleLine = true,
                modifier = Modifier.weight(1f),
                trailingIcon = {
                    IconButton(onClick = { showStartTimePicker = true }) {
                        Icon(Icons.Filled.Schedule, contentDescription = "اختر الوقت")
                    }
                }
            )
            OutlinedTextField(
                value = if (endTime.isBlank()) "" else formatArabicTime(endTime),
                onValueChange = {},
                label = { Text("وقت النهاية") },
                readOnly = true,
                singleLine = true,
                modifier = Modifier.weight(1f),
                trailingIcon = {
                    IconButton(onClick = { showEndTimePicker = true }) {
                        Icon(Icons.Filled.Schedule, contentDescription = "اختر الوقت")
                    }
                }
            )
        }
        OutlinedTextField(
            value = numWorkers, onValueChange = { numWorkers = it.digitsOnly() },
            label = { Text("عدد العمال المطلوبين") }, singleLine = true,
            visualTransformation = ArabicDigitsTransformation,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Next),
            modifier = Modifier.fillMaxWidth()
        )
        OutlinedTextField(
            value = wageAmount, onValueChange = { wageAmount = it.digitsOnly() },
            label = { Text("الأجر (بالشيكل الكامل)") }, singleLine = true,
            visualTransformation = ArabicDigitsTransformation,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
            modifier = Modifier.fillMaxWidth()
        )

        if (sectors.isNotEmpty()) {
            Text("القطاع", style = MaterialTheme.typography.labelMedium)
            androidx.compose.foundation.layout.FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                sectors.forEach { option ->
                    FilterChip(selected = sector == option.value, onClick = { sector = option.value },
                        label = { Text(option.label) })
                }
            }
        }

        // Wage basis selector
        Text("أساس الأجر", style = MaterialTheme.typography.labelMedium)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("PER_DAY" to "يومي", "PER_HOUR" to "بالساعة", "PER_TASK" to "بالمهمة").forEach { (code, label) ->
                FilterChip(
                    selected = wageBasis == code,
                    onClick = { wageBasis = code },
                    label = { Text(label) }
                )
            }
        }

        // Payment: always Jawwal Pay, set by the server — nothing to choose.
        Text(
            footnote,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )

        Spacer(Modifier.height(8.dp))

        Button(
            onClick = {
                onSubmit(
                    JobFormInput(
                        title = title,
                        description = description,
                        locationAddress = locationAddress,
                        locationCity = locationCity,
                        workDate = workDate,
                        startTime = startTime,
                        endTime = endTime,
                        numWorkers = numWorkers.toIntOrNull() ?: 1,
                        wageAmountIls = wageAmount.toLongOrNull() ?: 0L,
                        wageBasis = wageBasis,
                        category = sector,
                    )
                )
            },
            enabled = !isLoading,
            modifier = Modifier.fillMaxWidth()
        ) {
            if (isLoading) {
                CircularProgressIndicator(
                    modifier = Modifier.height(20.dp),
                    strokeWidth = 2.dp,
                    color = MaterialTheme.colorScheme.onPrimary
                )
            } else {
                Text(submitLabel, style = MaterialTheme.typography.labelLarge)
            }
        }

        Spacer(Modifier.height(24.dp))
    }

    if (showDatePicker) {
        DatePickerDialog(
            onDismissRequest = { showDatePicker = false },
            confirmButton = {
                TextButton(onClick = {
                    datePickerState.selectedDateMillis?.let { millis ->
                        val cal = Calendar.getInstance(TimeZone.getTimeZone("UTC"))
                        cal.timeInMillis = millis
                        workDate = isoDate(
                            cal.get(Calendar.YEAR),
                            cal.get(Calendar.MONTH) + 1,
                            cal.get(Calendar.DAY_OF_MONTH)
                        )
                    }
                    showDatePicker = false
                }) { Text("تأكيد") }
            },
            dismissButton = {
                TextButton(onClick = { showDatePicker = false }) { Text("إلغاء") }
            }
        ) {
            // The typed-date mode would parse the phone's date format; picking from the calendar is enough.
            ArabicDigitsPicker { DatePicker(state = datePickerState, showModeToggle = false) }
        }
    }

    if (showStartTimePicker) {
        AlertDialog(
            onDismissRequest = { showStartTimePicker = false },
            title = { Text("وقت البداية") },
            text = { ArabicDigitsPicker { TimePicker(state = startTimeState) } },
            confirmButton = {
                TextButton(onClick = {
                    startTime = isoTime(startTimeState.hour, startTimeState.minute)
                    showStartTimePicker = false
                }) { Text("تأكيد") }
            },
            dismissButton = {
                TextButton(onClick = { showStartTimePicker = false }) { Text("إلغاء") }
            }
        )
    }

    if (showEndTimePicker) {
        AlertDialog(
            onDismissRequest = { showEndTimePicker = false },
            title = { Text("وقت النهاية") },
            text = { ArabicDigitsPicker { TimePicker(state = endTimeState) } },
            confirmButton = {
                TextButton(onClick = {
                    endTime = isoTime(endTimeState.hour, endTimeState.minute)
                    showEndTimePicker = false
                }) { Text("تأكيد") }
            },
            dismissButton = {
                TextButton(onClick = { showEndTimePicker = false }) { Text("إلغاء") }
            }
        )
    }
}
