package com.yawmiyati.app.ui.screens.worker

import com.yawmiyati.app.data.placements.PlacementErrors
import com.yawmiyati.app.data.placements.isPlacementDay
import com.yawmiyati.app.ui.screens.placements.NoteBox
import com.yawmiyati.app.ui.screens.placements.PlacementBadge
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.ui.components.ConfirmCancelDialog
import com.yawmiyati.app.ui.components.rememberWageAcknowledgeGate
import com.yawmiyati.app.viewmodels.WorkerAssignmentActionState
import com.yawmiyati.app.viewmodels.WorkerAssignmentDetailViewModel
import com.yawmiyati.app.ui.utils.toArabicAmountDisplay
import com.yawmiyati.app.ui.utils.StatusLabels
import com.yawmiyati.app.ui.utils.formatArabicTime
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.viewmodels.canWorkerCancel
import com.yawmiyati.app.viewmodels.hasStarted
import com.yawmiyati.app.viewmodels.nowInGaza
import com.yawmiyati.app.ui.components.Refreshable
import com.yawmiyati.app.ui.screens.placements.Muted
import com.yawmiyati.app.viewmodels.PlacementLogic
import com.yawmiyati.app.viewmodels.workDayReached

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun WorkerAssignmentDetailScreen(
    assignmentId: String,
    workerPhone: String = "",
    businessPhone: String = "",
    assignmentStatus: String = "",
    onBack: () -> Unit,
    /** A generated day of a placement seat: its wage is confirmed by period from the seat's screen. */
    onOpenSeat: (seatId: Int) -> Unit = {},
    viewModel: WorkerAssignmentDetailViewModel = viewModel()
) {
    val context = LocalContext.current
    val actionState by viewModel.actionState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }
    var showCancelDialog by remember { mutableStateOf(false) }
    var showDisputeDialog by remember { mutableStateOf(false) }
    val acknowledge = rememberWageAcknowledgeGate { id, password -> viewModel.acknowledgeWage(id, password) }
    var disputeReason by remember { mutableStateOf("") }

    val wages by viewModel.wagesForAssignment.collectAsState()
    val assignment by viewModel.assignment.collectAsState()
    val attendanceState by viewModel.attendanceState.collectAsState()
    val completionState by viewModel.completionState.collectAsState()
    // The navigation argument can be stale (accepted, finished, cancelled since); prefer the server's.
    val status = assignment?.status ?: assignmentStatus
    // Opened from a notification by id alone: the business's phone comes from the server.
    val businessPhone = businessPhone.ifBlank { assignment?.businessPhone.orEmpty() }
    val now = nowInGaza()

    LaunchedEffect(assignmentId) { viewModel.load(assignmentId) }

    val isLoading = actionState is WorkerAssignmentActionState.Loading

    LaunchedEffect(actionState) {
        when (actionState) {
            is WorkerAssignmentActionState.Success -> {
                showCancelDialog = false
                showDisputeDialog = false
                snackbarHostState.showSnackbar("تم بنجاح")
                viewModel.resetActionState()
            }
            is WorkerAssignmentActionState.Error -> {
                showCancelDialog = false
                showDisputeDialog = false
                snackbarHostState.showSnackbar((actionState as WorkerAssignmentActionState.Error).message)
                viewModel.resetActionState()
            }
            else -> {}
        }
    }

    if (showCancelDialog) {
        ConfirmCancelDialog(
            title = "إلغاء المهمة",
            body = "هل أنت متأكد أنك تريد إلغاء هذه المهمة؟",
            isLoading = isLoading,
            onConfirm = { reason -> viewModel.cancelAssignment(assignmentId, reason) },
            onDismiss = { showCancelDialog = false }
        )
    }

    if (showDisputeDialog) {
        AlertDialog(
            onDismissRequest = { showDisputeDialog = false },
            title = { Text("الاعتراض على الأجر") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("اشرح سبب الاعتراض:")
                    OutlinedTextField(
                        value = disputeReason,
                        onValueChange = { disputeReason = it },
                        modifier = Modifier.fillMaxWidth(),
                        minLines = 2
                    )
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        wages?.let { viewModel.disputeWage(it.id, disputeReason) }
                    },
                    enabled = disputeReason.isNotBlank() && !isLoading
                ) { Text("تأكيد الاعتراض") }
            },
            dismissButton = {
                TextButton(onClick = { showDisputeDialog = false }) { Text("إلغاء") }
            }
        )
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(if (assignment?.isPlacementDay == true) PlacementLogic.DayWords.TITLE else "تفاصيل المهمة") },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع")
                    }
                }
            )
        },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { padding ->
        Refreshable(
            isRefreshing = false,
            onRefresh = { viewModel.refresh(assignmentId) },
            modifier = Modifier.padding(padding)
        ) {
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(16.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(16.dp)
            ) {
                // Business contact card
                if (businessPhone.isNotBlank()) {
                    Card(modifier = Modifier.fillMaxWidth()) {
                        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            val placementDay = assignment?.isPlacementDay == true
                            Text(
                                if (placementDay) PlacementLogic.DayWords.HOST else
                                "صاحب العمل",
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                            // a placement day: the host's name (already in the assignment JSON), the number under it
                            val hostName = assignment?.businessName.orEmpty()
                            if (placementDay && hostName.isNotBlank()) {
                                Text(hostName, style = MaterialTheme.typography.titleMedium)
                                Muted(businessPhone)
                            } else {
                                Text(businessPhone, style = MaterialTheme.typography.titleMedium)
                            }
                            val localPhone = if (businessPhone.startsWith("+970"))
                                "0" + businessPhone.removePrefix("+970")
                            else businessPhone
                            val waPhone = businessPhone.replace("+", "")
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                OutlinedButton(
                                    onClick = {
                                        context.startActivity(
                                            Intent(Intent.ACTION_DIAL, Uri.parse("tel:$localPhone"))
                                        )
                                    },
                                    modifier = Modifier.weight(1f)
                                ) { Text("اتصال") }
                                OutlinedButton(
                                    onClick = {
                                        context.startActivity(
                                            Intent(Intent.ACTION_VIEW, Uri.parse("https://wa.me/$waPhone"))
                                        )
                                    },
                                    modifier = Modifier.weight(1f)
                                ) { Text("واتساب") }
                            }
                        }
                    }
                }
    
                // Status / wage confirmation card
                Card(modifier = Modifier.fillMaxWidth()) {
                    Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text(
                            if (assignment?.isPlacementDay == true) PlacementLogic.DayWords.STATUS else "حالة المهمة",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        if (assignment?.isPlacementDay == true) PlacementBadge()
                        when (status) {
                            "OFFERED" -> {
                                Text("اختارك صاحب العمل — أكّد حضورك من «طلباتي»", style = MaterialTheme.typography.bodyLarge)
                            }
                            "ACCEPTED", "ACTIVE" -> {
                                val current = assignment
                                // The work section (check-in, «أتممت يوم عملي واطلب أجري») opens on the work day.
                            if (current != null && !current.workDayReached(now.toLocalDate())) {
                                    if (current.isPlacementDay) {
                                        // a placement day before its date reads as its seat calendar does: «قادم», then when it starts
                                        Text(PlacementLogic.DayWords.UPCOMING, style = MaterialTheme.typography.titleMedium,
                                            fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.primary)
                                        Text(
                                            PlacementLogic.DayWords.upcomingLine(formatArabicDate(current.jobWorkDate.orEmpty()),
                                                formatArabicTime(current.jobStartTime.orEmpty())),
                                            style = MaterialTheme.typography.bodyLarge,
                                            color = MaterialTheme.colorScheme.tertiary
                                        )
                                    } else
                                    Text(
                                        "مقبولة — تبدأ ${formatArabicDate(current.jobWorkDate.orEmpty())} " +
                                            "الساعة ${formatArabicTime(current.jobStartTime.orEmpty())}",
                                        style = MaterialTheme.typography.bodyLarge,
                                        color = MaterialTheme.colorScheme.tertiary
                                    )
                                } else {
                                    WorkerWorkSection(
                                        workerPhone = current?.workerPhone ?: workerPhone,
                                        today = now.toLocalDate().toString(),
                                        attendanceState = attendanceState,
                                        completionState = completionState,
                                        isLoading = isLoading,
                                        onCheckIn = { viewModel.submitAttendance(assignmentId, now.toLocalDate().toString(), "") },
                                        onConfirmAttendance = { viewModel.confirmAttendance(assignmentId, it) },
                                        onDisputeAttendance = { viewModel.disputeAttendance(assignmentId, it) },
                                        onFinish = { hours, notes -> viewModel.submitCompletion(assignmentId, hours, notes) },
                                        onConfirmCompletion = { viewModel.confirmCompletion(assignmentId) },
                                        onDisputeCompletion = { viewModel.disputeCompletion(assignmentId) },
                                        finishLabel = current?.completionLabel?.takeIf { it.isNotBlank() } ?: DEFAULT_FINISH_LABEL,
                                        dayState = current?.placements?.state,
                                        dayStateDisplay = current?.placements?.stateDisplay,
                                        placementDay = current?.isPlacementDay == true,
                                    )
                                }
                            }
                            "COMPLETED" -> {
                                val wage = wages
                                val seatId = assignment?.placementSeatId
                                if (seatId != null) {
                                    // Never «تأكيد الاستلام» or «اعتراض» day by day: the period is confirmed once from the seat.
                                    Text("✓ سُجِّل يوم العمل", style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.tertiary)
                                    NoteBox(PlacementErrors.PERIOD_ONLY)
                                    Button(onClick = { onOpenSeat(seatId) }, modifier = Modifier.fillMaxWidth()) { Text("أجور الفترات من صفحة المقعد") }
                                } else if (wage != null && wage.status == "AWAITING_ACK") {
                                    Text("تأكيد استلام الأجر", style = MaterialTheme.typography.titleMedium)
                                    Text(
                                        wage.amountDisplay.toArabicAmountDisplay(),
                                        style = MaterialTheme.typography.headlineSmall,
                                        color = MaterialTheme.colorScheme.primary
                                    )
                                    val methodLabel = when (wage.declarations.firstOrNull()?.paymentMethod) {
                                        "JAWWAL_PAY"       -> "جوال باي"
                                        "PALPAY"           -> "بال باي"
                                        "BANK_OF_PALESTINE" -> "بنك فلسطين"
                                        else               -> ""
                                    }
                                    if (methodLabel.isNotBlank()) {
                                        Text(
                                            methodLabel,
                                            style = MaterialTheme.typography.bodyMedium,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant
                                        )
                                    }
                                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                        Button(
                                            onClick = { acknowledge(wage.id) },
                                            enabled = !isLoading,
                                            modifier = Modifier.weight(1f)
                                        ) { Text("تأكيد الاستلام") }
                                        OutlinedButton(
                                            onClick = { showDisputeDialog = true },
                                            enabled = !isLoading,
                                            colors = ButtonDefaults.outlinedButtonColors(
                                                contentColor = MaterialTheme.colorScheme.error
                                            ),
                                            modifier = Modifier.weight(1f)
                                        ) { Text("اعتراض") }
                                    }
                                } else if (wage != null && wage.status in listOf("VERIFIED_PAID", "DECLARED")) {
                                    Text(
                                        "✓ تم دفع أجرك",
                                        style = MaterialTheme.typography.bodyLarge,
                                        color = MaterialTheme.colorScheme.tertiary
                                    )
                                } else if (wage != null) {
                                    Text(
                                        "الأجر: ${StatusLabels.wageForWorker(wage.status)}",
                                        style = MaterialTheme.typography.bodyLarge,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                } else {
                                    Text(
                                        "جاري تحميل بيانات الأجر...",
                                        style = MaterialTheme.typography.bodyLarge,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                }
                            }
                            "CANCELLED" -> {
                                Text(
                                    "ملغاة",
                                    style = MaterialTheme.typography.bodyLarge,
                                    color = MaterialTheme.colorScheme.error
                                )
                            }
                            "DECLINED" -> {
                                Text(
                                    "مرفوضة",
                                    style = MaterialTheme.typography.bodyLarge,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                            else -> {
                                Text(
                                    StatusLabels.assignment(status),
                                    style = MaterialTheme.typography.bodyLarge,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                        }
                    }
                }
    
                // A placement day is never cancelled one by one: the seat's exits instead (the server refuses the cancel).
                val placementTask = assignment?.takeIf { it.isPlacementDay }
                if (placementTask != null) {
                    if (placementTask.canWorkerCancel(now.toLocalDate())) Muted(PlacementLogic.DayWords.NO_CANCEL_WORKER)
                } else
                // Cancel: accepted, and only before the work day (the server refuses after).
                if (assignment?.canWorkerCancel(now.toLocalDate()) ?: (status == "ACCEPTED")) {
                    OutlinedButton(
                        onClick = { showCancelDialog = true },
                        enabled = !isLoading,
                        modifier = Modifier.fillMaxWidth(),
                        colors = ButtonDefaults.outlinedButtonColors(
                            contentColor = MaterialTheme.colorScheme.error
                        ),
                        border = BorderStroke(1.dp, MaterialTheme.colorScheme.error)
                    ) { Text("إلغاء المهمة") }
                }
    
                Spacer(Modifier.height(8.dp))
            }
        }
    }
}
