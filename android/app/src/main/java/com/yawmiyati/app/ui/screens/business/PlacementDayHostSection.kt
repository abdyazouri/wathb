package com.yawmiyati.app.ui.screens.business

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.data.api.AssignmentResponse
import com.yawmiyati.app.ui.components.NotDoneDialog
import com.yawmiyati.app.viewmodels.PlacementLogic
import com.yawmiyati.app.viewmodels.PlacementLogic.HostDayAction
import java.time.LocalDate
import java.time.ZoneId

/**
 * The host's side of a generated placement day («المهام» card and the task screen): the seat calendar's state, and a
 * button only where that state allows the action (PlacementLogic.hostDayAction). A day is never recorded by the host
 * alone: «تأكيد إتمام اليوم» with no record of the worker sends a request the worker confirms.
 */
@Composable
fun PlacementDayHostSection(
    assignment: AssignmentResponse,
    isActionLoading: Boolean,
    onComplete: () -> Unit,
    onNotDone: (category: String, notes: String) -> Unit,
    today: String = LocalDate.now(ZoneId.of("Asia/Gaza")).toString(),
) {
    var askRecord by remember { mutableStateOf(false) }
    var showNotDone by remember { mutableStateOf(false) }
    val w = PlacementLogic.DayWords
    val action = PlacementLogic.hostDayAction(
        state = assignment.placements?.state, completionStatus = assignment.completionStatus,
        requestedByWorker = assignment.completionRequestedByWorker,
        isWorkDay = assignment.jobWorkDate?.take(10) == today, assignmentStatus = assignment.status)
    if (askRecord) AlertDialog(
        onDismissRequest = { askRecord = false },
        title = { Text(w.HOST_CONFIRM) },
        text = { Text(w.HOST_RECORD_DIALOG) },
        confirmButton = { TextButton(onClick = { askRecord = false; onComplete() }, enabled = !isActionLoading) { Text(w.HOST_CONFIRM) } },
        dismissButton = { TextButton(onClick = { askRecord = false }) { Text("تراجع") } }
    )
    if (showNotDone) NotDoneDialog(
        isLoading = isActionLoading,
        onConfirm = { category, notes -> showNotDone = false; onNotDone(category, notes) },
        onDismiss = { showNotDone = false }
    )
    when (action) {
        HostDayAction.RECORD -> Button(onClick = { askRecord = true }, enabled = !isActionLoading, modifier = Modifier.fillMaxWidth()) {
            Text(w.HOST_CONFIRM)
        }
        HostDayAction.CONFIRM -> {
            Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = MaterialTheme.shapes.small, modifier = Modifier.fillMaxWidth()) {
                Text(w.HOST_CARD, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onPrimaryContainer,
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp))
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = onComplete, enabled = !isActionLoading, modifier = Modifier.weight(1f)) { Text(w.HOST_CONFIRM) }
                OutlinedButton(onClick = { showNotDone = true }, enabled = !isActionLoading,
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
                    modifier = Modifier.weight(1f)) { Text("لم يتم العمل") }
            }
        }
        HostDayAction.WAITING_WORKER -> Text(w.HOST_WAITING, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        HostDayAction.RECORDED -> Text(w.HOST_RECORDED_DONE, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.tertiary)
        HostDayAction.ABSENT -> Text(w.HOST_ABSENT, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error)
        HostDayAction.EXCUSED -> Text(w.HOST_EXCUSED, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        HostDayAction.DISPUTED -> Text(w.DISPUTED, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error)
        HostDayAction.NONE -> Unit
    }
}

/** The seat calendar's word for the day («قادم», «حضر», «أتمّ», «مسجَّل», «غائب», «غائب بعذر») as the card's badge. */
@Composable
fun PlacementDayBadge(stateDisplay: String) {
    val color = MaterialTheme.colorScheme.primary
    Surface(color = color.copy(alpha = 0.12f), shape = MaterialTheme.shapes.small) {
        Text(stateDisplay, style = MaterialTheme.typography.labelSmall, color = color,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp))
    }
}
