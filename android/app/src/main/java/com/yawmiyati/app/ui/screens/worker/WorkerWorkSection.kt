package com.yawmiyati.app.ui.screens.worker

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.data.api.AttendanceResponse
import com.yawmiyati.app.data.api.CompletionResponse
import com.yawmiyati.app.ui.utils.StatusLabels
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.viewmodels.PlacementLogic
import com.yawmiyati.app.viewmodels.WorkerAttendanceUiState
import com.yawmiyati.app.viewmodels.WorkerCompletionUiState

/**
 * «مهامي» → task details once the start time has come: check in, finish the job, and
 * confirm or dispute what the business recorded.
 */
const val DEFAULT_FINISH_LABEL = "أتممت يوم عملي واطلب أجري"

@Composable
fun WorkerWorkSection(
    workerPhone: String,
    today: String,  // YYYY-MM-DD, Gaza time
    attendanceState: WorkerAttendanceUiState,
    completionState: WorkerCompletionUiState,
    isLoading: Boolean,
    onCheckIn: () -> Unit,
    onConfirmAttendance: (recordId: String) -> Unit,
    onDisputeAttendance: (recordId: String) -> Unit,
    onFinish: (hoursWorked: String?, notes: String) -> Unit,
    onConfirmCompletion: () -> Unit,
    onDisputeCompletion: () -> Unit,
    /** The server's completion_label: «أتممت يوم عملي» on a placement day (its wage comes with the period). */
    finishLabel: String = DEFAULT_FINISH_LABEL,
    /** A generated day of a placement seat: the day's words and the seat calendar's state, never the daily text. */
    placementDay: Boolean = false,
    /** The server's `placements.state` and its label: an absent or excused day offers nothing to press. */
    dayState: String? = null,
    dayStateDisplay: String? = null,
) {
    var showFinishDialog by remember { mutableStateOf(false) }
    val records = (attendanceState as? WorkerAttendanceUiState.Success)?.records.orEmpty()
    val completion = (completionState as? WorkerCompletionUiState.Submitted)?.record
    fun mine(phone: String) = phone == workerPhone

    if (showFinishDialog) {
        FinishTaskDialog(
            title = finishLabel,
            body = if (placementDay) PlacementLogic.DayWords.REQUEST else null,
            onDismiss = { showFinishDialog = false },
            onConfirm = { hours, notes ->
                showFinishDialog = false
                onFinish(hours, notes)
            }
        )
    }

    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        // a placement day reads as its seat calendar does («قادم», «حضر», «أتمّ», «مسجَّل»); a daily task «العمل جارٍ»
        val closed = placementDay && PlacementLogic.dayClosed(dayState)  // «غائب» / «غائب بعذر»: nothing to press
        val heading = if (placementDay) (if (closed) dayStateDisplay.orEmpty() else PlacementLogic.dayHeading(records.isNotEmpty(), completion?.status)) else "العمل جارٍ"
        Text(heading, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold,
            color = MaterialTheme.colorScheme.primary)

        // ── Attendance ──
        Text("الحضور", style = MaterialTheme.typography.labelLarge)
        records.forEach { r -> AttendanceRow(r, mine(r.submittedByPhone), isLoading, onConfirmAttendance, onDisputeAttendance, placementDay) }
        if (attendanceState is WorkerAttendanceUiState.Empty) {
            Text("لم يُسجَّل حضور بعد.", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        val checkedInToday = records.any { it.workDate.take(10) == today }
        if (closed) Text(PlacementLogic.DayWords.WORKER_ABSENT, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error)
        if (!closed && !checkedInToday && completion == null && attendanceState !is WorkerAttendanceUiState.Loading) {
            OutlinedButton(onClick = onCheckIn, enabled = !isLoading, modifier = Modifier.fillMaxWidth()) {
                Text("سجّل حضوري اليوم")
            }
        }

        HorizontalDivider()

        // ── Finishing the job ──
        Text(if (placementDay) PlacementLogic.DayWords.FINISH else "إنهاء المهمة", style = MaterialTheme.typography.labelLarge)
        when {
            closed -> Unit
            completionState is WorkerCompletionUiState.Loading -> Unit
            completionState is WorkerCompletionUiState.Error ->
                Text(completionState.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            completion == null -> {
                Text(if (finishLabel == DEFAULT_FINISH_LABEL)
                        "عند انتهاء الشغل اضغط «أتممت يوم عملي واطلب أجري». يؤكد صاحب العمل، وإن لم يرد خلال ٢٤ ساعة يتأكد تلقائيًا."
                     else "عند انتهاء الشغل اضغط «$finishLabel». تؤكده الجهة المستضيفة فيُسجَّل اليوم ويُدفع أجره مع الفترة.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Button(onClick = { showFinishDialog = true }, enabled = !isLoading, modifier = Modifier.fillMaxWidth()) {
                    Text(finishLabel)
                }
            }
            else -> CompletionStatus(completion, mine(completion.submittedByPhone), isLoading, onConfirmCompletion, onDisputeCompletion, placementDay)
        }
    }
}

@Composable
private fun AttendanceRow(
    record: AttendanceResponse,
    mine: Boolean,
    isLoading: Boolean,
    onConfirm: (String) -> Unit,
    onDispute: (String) -> Unit,
    placementDay: Boolean = false,
) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(
            if (placementDay) "${StatusLabels.attendance(record.status)} · ${formatArabicDate(record.workDate)}" + (if (mine) "" else " ${PlacementLogic.DayWords.BY_HOST}") else
            "${formatArabicDate(record.workDate)} — ${StatusLabels.attendance(record.status)}" +
                if (mine) "" else " (سجّله صاحب العمل)",
            style = MaterialTheme.typography.bodyMedium
        )
        if (!mine && record.status == "SUBMITTED") {
            ConfirmOrDispute(isLoading, onConfirm = { onConfirm(record.id) }, onDispute = { onDispute(record.id) })
        }
    }
}

@Composable
private fun CompletionStatus(
    record: CompletionResponse,
    mine: Boolean,
    isLoading: Boolean,
    onConfirm: () -> Unit,
    onDispute: () -> Unit,
    placementDay: Boolean = false,
) {
    val w = PlacementLogic.DayWords
    when (record.status) {
        "SUBMITTED" -> if (mine) {
            if (placementDay) Text(w.SENT, style = MaterialTheme.typography.bodyMedium) else
            Text("✓ أرسلت طلب أجرك. بانتظار صاحب العمل، ويتأكد تلقائيًا بعد ٢٤ ساعة إن لم يرد.",
                style = MaterialTheme.typography.bodyMedium)
        } else {
            if (placementDay) Text(w.HOST_RECORDED, style = MaterialTheme.typography.bodyMedium) else
            Text("سجّل صاحب العمل أن المهمة انتهت. هل هذا صحيح؟", style = MaterialTheme.typography.bodyMedium)
            ConfirmOrDispute(isLoading, onConfirm, onDispute)
        }
        "CONFIRMED" -> Text(if (placementDay) w.RECORDED else "✓ تم تأكيد إنهاء المهمة.", color = MaterialTheme.colorScheme.tertiary,
            style = MaterialTheme.typography.bodyMedium)
        "DISPUTED" -> Text(if (placementDay) w.DISPUTED else "تم الاعتراض على إتمام العمل، والنزاع لدى مشرف وَثْب.", color = MaterialTheme.colorScheme.error,
            style = MaterialTheme.typography.bodyMedium)
        else -> Text(StatusLabels.completion(record.status), style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
private fun ConfirmOrDispute(isLoading: Boolean, onConfirm: () -> Unit, onDispute: () -> Unit) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Button(onClick = onConfirm, enabled = !isLoading, modifier = Modifier.weight(1f)) { Text("أؤكد") }
        OutlinedButton(
            onClick = onDispute,
            enabled = !isLoading,
            colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
            modifier = Modifier.weight(1f)
        ) { Text("أعترض") }
    }
}

@Composable
private fun FinishTaskDialog(onDismiss: () -> Unit, onConfirm: (hoursWorked: String?, notes: String) -> Unit, title: String = DEFAULT_FINISH_LABEL,
                             /** A placement day's own sentence; null keeps the daily one. */
                             body: String? = null) {
    var hours by remember { mutableStateOf("") }
    var notes by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (body != null) Text(body) else
                Text("سيصل طلب أجرك إلى صاحب العمل الآن. إن لم يرد خلال ٢٤ ساعة يتأكد إتمام العمل تلقائيًا ويصبح أجرك مستحقًا.")
                OutlinedTextField(
                    value = hours,
                    onValueChange = { v -> hours = v.filter { it.isDigit() || it == '.' }.take(5) },
                    label = { Text("ساعات العمل (اختياري)") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                    modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(
                    value = notes,
                    onValueChange = { notes = it },
                    label = { Text("ملاحظات (اختياري)") },
                    minLines = 2,
                    modifier = Modifier.fillMaxWidth()
                )
            }
        },
        confirmButton = {
            Button(onClick = { onConfirm(hours.ifBlank { null }, notes.trim()) }) { Text("إرسال الطلب") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("إلغاء") } }
    )
}
