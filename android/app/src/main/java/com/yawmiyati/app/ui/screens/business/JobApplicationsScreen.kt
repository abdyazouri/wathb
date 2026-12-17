package com.yawmiyati.app.ui.screens.business

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.ui.graphics.Color
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.api.JobApplicationResponse
import com.yawmiyati.app.ui.components.EmptyState
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.ui.components.ReportDialog
import com.yawmiyati.app.ui.components.SupportBadge
import com.yawmiyati.app.ui.components.SupportedNote
import com.yawmiyati.app.viewmodels.ApplicationActionState
import com.yawmiyati.app.viewmodels.ApplicationsUiState
import com.yawmiyati.app.viewmodels.JobApplicationsViewModel
import com.yawmiyati.app.viewmodels.ModerationState
import com.yawmiyati.app.ui.utils.StatusLabels
import com.yawmiyati.app.ui.components.PullableState
import com.yawmiyati.app.ui.components.Refreshable

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun JobApplicationsScreen(
    jobId: String,
    onBack: () -> Unit,
    onManageAssignment: (assignmentId: String, workerPhone: String, assignmentStatus: String) -> Unit = { _, _, _ -> },
    viewModel: JobApplicationsViewModel = viewModel()
) {
    val uiState by viewModel.uiState.collectAsState()
    val job by viewModel.job.collectAsState()
    val actionState by viewModel.actionState.collectAsState()
    val reportState by viewModel.reportState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }
    var reportAppId by rememberSaveable { mutableStateOf<String?>(null) }

    LaunchedEffect(jobId) { viewModel.loadApplications(jobId) }

    LaunchedEffect(actionState) {
        if (actionState is ApplicationActionState.Error) {
            snackbarHostState.showSnackbar((actionState as ApplicationActionState.Error).message)
            viewModel.resetActionState()
        }
    }

    LaunchedEffect(reportState) {
        val s = reportState
        if (s is ModerationState.Reported) {
            reportAppId = null
            snackbarHostState.showSnackbar(s.message)
            viewModel.resetReportState()
        }
    }

    reportAppId?.let { appId ->
        ReportDialog(
            title = "إبلاغ عن هذا العامل",
            isLoading = reportState is ModerationState.Loading,
            error = (reportState as? ModerationState.Error)?.message,
            offerBlock = true,
            onSend = { reason, note, block -> viewModel.reportApplicant(appId, reason, note, block) },
            onDismiss = { reportAppId = null; viewModel.resetReportState() }
        )
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("طلبات التقدّم") },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع")
                    }
                }
            )
        },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { padding ->
        Column(modifier = Modifier.padding(padding)) {
            // «هذه الفرصة مدعومة من …» when the job belongs to an open programme.
            job?.let {
                SupportBadge(it.support, it.supportedNote,
                    modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 8.dp))
            }
            Refreshable(
                isRefreshing = false,
                onRefresh = { viewModel.loadApplications(jobId) },
                modifier = Modifier.weight(1f)
            ) {
                when (val state = uiState) {
                    is ApplicationsUiState.Loading -> PullableState { LoadingIndicator() }
                    is ApplicationsUiState.Empty   -> PullableState { EmptyState(
                        message = "لا توجد طلبات لفرصة العمل هذه بعد",
                        modifier = Modifier.fillMaxSize()
                    ) }
                    is ApplicationsUiState.Error   -> PullableState { ErrorMessage(
                        message = state.message,
                        onRetry = { viewModel.loadApplications(jobId) }
                    ) }
                    is ApplicationsUiState.Success -> {
                        LazyColumn(
                            modifier = Modifier
                                .padding(horizontal = 16.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            item { Spacer(Modifier.height(8.dp)) }
                            items(state.applications, key = { it.id }) { app ->
                                ApplicationCard(
                                    application = app,
                                    isActionLoading = actionState is ApplicationActionState.Loading,
                                    onOffer  = { viewModel.offerApplication(app.id) },
                                    onReject = { viewModel.rejectApplication(app.id) },
                                    onReport = { reportAppId = app.id },
                                    onManageAssignment = {
                                        val assignId = app.assignmentId
                                        if (assignId != null) onManageAssignment(assignId, app.workerPhone ?: "", app.assignmentStatus ?: "")
                                    }
                                )
                            }
                            item { Spacer(Modifier.height(16.dp)) }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ApplicationCard(
    application: JobApplicationResponse,
    isActionLoading: Boolean,
    onOffer: () -> Unit,
    onReject: () -> Unit,
    onReport: () -> Unit,
    onManageAssignment: () -> Unit = {}
) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Row(
                        verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        if (!application.workerName.isNullOrBlank()) {
                            Text(
                                text = application.workerName,
                                style = MaterialTheme.typography.titleSmall
                            )
                        }
                        VerificationBadge(application.workerIsVerified)
                    }
                    if (!application.workerPhone.isNullOrBlank()) {
                        Text(
                            text = application.workerPhone,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                }
                ApplicationStatusChip(application.status)
            }

            if (application.coverNote.isNotBlank()) {
                Text(
                    text = application.coverNote,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }

            Text(
                text = "تاريخ التقديم: ${application.appliedAt.take(10)}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            if (application.status == "PENDING") {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        onClick = onOffer,
                        enabled = !isActionLoading,
                        modifier = Modifier.weight(1f)
                    ) {
                        Text("عرض فرصة العمل")
                    }
                    OutlinedButton(
                        onClick = onReject,
                        enabled = !isActionLoading,
                        colors = ButtonDefaults.outlinedButtonColors(
                            contentColor = MaterialTheme.colorScheme.error
                        ),
                        modifier = Modifier.weight(1f)
                    ) {
                        Text("رفض")
                    }
                }
            } else if (application.status == "OFFERED") {
                OutlinedButton(
                    onClick = onReject,
                    enabled = !isActionLoading,
                    colors = ButtonDefaults.outlinedButtonColors(
                        contentColor = MaterialTheme.colorScheme.error
                    ),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text("سحب العرض")
                }
            } else if (application.status == "ACCEPTED" && application.assignmentId != null) {
                Button(
                    onClick = onManageAssignment,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text("إدارة المهمة والحضور")
                }
            }

            TextButton(
                onClick = onReport,
                modifier = Modifier.align(androidx.compose.ui.Alignment.End)
            ) {
                Text(
                    "إبلاغ عن هذا العامل",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
    }
}

@Composable
private fun VerificationBadge(isVerified: Boolean) {
    val (label, containerColor, contentColor) = if (isVerified) {
        Triple("موثّق", Color(0xFF2E7D32), Color.White)
    } else {
        Triple("غير موثّق", MaterialTheme.colorScheme.surfaceVariant,
            MaterialTheme.colorScheme.onSurfaceVariant)
    }
    Surface(
        shape = MaterialTheme.shapes.small,
        color = containerColor,
        contentColor = contentColor,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp)
        )
    }
}

@Composable
private fun ApplicationStatusChip(status: String) {
    val label = StatusLabels.applicationForBusiness(status)
    val color = when (status) {
        "PENDING"   -> MaterialTheme.colorScheme.secondary
        "OFFERED"   -> MaterialTheme.colorScheme.primary
        "ACCEPTED"  -> MaterialTheme.colorScheme.tertiary
        "REJECTED"  -> MaterialTheme.colorScheme.error
        "WITHDRAWN" -> MaterialTheme.colorScheme.onSurfaceVariant
        "CANCELLED" -> MaterialTheme.colorScheme.error
        else        -> MaterialTheme.colorScheme.onSurfaceVariant
    }
    Text(
        text = label,
        style = MaterialTheme.typography.labelSmall,
        color = color
    )
}
