package com.yawmiyati.app.ui.screens.admin

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.api.AdminReportResponse
import com.yawmiyati.app.data.api.ReportPerson
import com.yawmiyati.app.data.moderation.ReportAction
import com.yawmiyati.app.data.moderation.ReportRules
import com.yawmiyati.app.ui.components.EmptyState
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.ui.components.PullableState
import com.yawmiyati.app.ui.components.Refreshable
import com.yawmiyati.app.ui.theme.WathbDeepTeal
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.theme.WathbTealLight
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.viewmodels.AdminReportsUiState
import com.yawmiyati.app.viewmodels.AdminReportsViewModel
import com.yawmiyati.app.viewmodels.ReportResolveState

/** «البلاغات»: reports on job opportunities (from workers) and on applicants (from businesses). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminReportsScreen(
    onBack: (() -> Unit)? = null,
    viewModel: AdminReportsViewModel = viewModel()
) {
    val uiState by viewModel.uiState.collectAsState()
    val openOnly by viewModel.openOnly.collectAsState()
    val resolveState by viewModel.resolveState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }
    var pending by remember { mutableStateOf<Pair<AdminReportResponse, ReportAction>?>(null) }

    LaunchedEffect(resolveState) {
        when (val s = resolveState) {
            is ReportResolveState.Done -> {
                pending = null
                snackbarHostState.showSnackbar("تم تحديث البلاغ")
                viewModel.resetResolveState()
            }
            is ReportResolveState.Error -> {
                pending = null
                snackbarHostState.showSnackbar(s.message)
                viewModel.resetResolveState()
            }
            else -> {}
        }
    }

    Scaffold(
        topBar = {
            if (onBack != null) AdminBackBar("البلاغات", onBack) else TopAppBar(title = { Text("البلاغات") })
        },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { padding ->
        Column(modifier = Modifier.fillMaxSize().padding(padding)) {
            Row(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier.padding(horizontal = 16.dp)
            ) {
                FilterChip(
                    selected = openOnly,
                    onClick = { viewModel.setOpenOnly(true) },
                    label = { Text("المفتوحة") }
                )
                FilterChip(
                    selected = !openOnly,
                    onClick = { viewModel.setOpenOnly(false) },
                    label = { Text("الكل") }
                )
            }

            Refreshable(
                isRefreshing = false,
                onRefresh = { viewModel.load() },
                modifier = Modifier
            ) {
                when (val state = uiState) {
                    is AdminReportsUiState.Loading -> PullableState { LoadingIndicator() }
                    is AdminReportsUiState.Empty -> PullableState { EmptyState(
                        message = if (openOnly) "لا توجد بلاغات مفتوحة" else "لا توجد بلاغات",
                        modifier = Modifier.fillMaxSize()
                    ) }
                    is AdminReportsUiState.Error -> PullableState { ErrorMessage(
                        message = state.message,
                        onRetry = { viewModel.load() }
                    ) }
                    is AdminReportsUiState.Success -> LazyColumn(
                        modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        item { Spacer(Modifier.height(4.dp)) }
                        items(state.reports, key = { it.id }) { report ->
                            ReportCard(
                                report = report,
                                enabled = resolveState !is ReportResolveState.Loading,
                                onAction = { action -> pending = report to action }
                            )
                        }
                        item { Spacer(Modifier.height(16.dp)) }
                    }
                }
            }
        }
    }

    pending?.let { (report, action) ->
        ResolveReportDialog(
            report = report,
            action = action,
            isLoading = resolveState is ReportResolveState.Loading,
            onDismiss = { pending = null },
            onConfirm = { note -> viewModel.resolve(report.id, action.value, note) }
        )
    }
}

private fun personLine(person: ReportPerson?): String {
    if (person == null) return "—"
    val name = person.name?.takeIf { it.isNotBlank() } ?: person.phone ?: "—"
    return "$name (${ReportRules.roleLabel(person.role)})"
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ReportCard(
    report: AdminReportResponse,
    enabled: Boolean,
    onAction: (ReportAction) -> Unit,
) {
    val actions = ReportAction.offeredFor(report.status, report.targetType)
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text(
                    report.reasonDisplay ?: ReportRules.REASONS.firstOrNull { it.value == report.reason }?.label ?: report.reason,
                    style = MaterialTheme.typography.titleSmall,
                    modifier = Modifier.weight(1f)
                )
                ReportStatusBadge(report.status, report.statusDisplay)
            }
            Text(
                formatArabicDate(report.createdAt),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Text("المُبلِّغ: ${personLine(report.reporter)}", style = MaterialTheme.typography.bodyMedium)
            Text("المُبلَّغ عنه: ${personLine(report.target)}", style = MaterialTheme.typography.bodyMedium)
            report.job?.let { job ->
                Text("فرصة العمل: ${job.title}", style = MaterialTheme.typography.bodyMedium)
            }
            if (!report.note.isNullOrBlank()) {
                Text(
                    "«${report.note}»",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            if (report.blocked || report.isTest) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (report.blocked) Tag("اختار الحظر", MaterialTheme.colorScheme.errorContainer, MaterialTheme.colorScheme.onErrorContainer)
                    if (report.isTest) Tag("بيانات اختبار", MaterialTheme.colorScheme.surfaceVariant, MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            if (report.status != "OPEN") {
                val done = ReportAction.fromValue(report.resolutionAction)?.label
                if (done != null) {
                    Text(
                        "الإجراء: $done" + (report.resolvedAt?.let { " — ${formatArabicDate(it)}" } ?: ""),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                if (!report.resolutionNote.isNullOrBlank()) {
                    Text(
                        "ملاحظة: ${report.resolutionNote}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            }
            if (actions.isNotEmpty()) {
                HorizontalDivider(modifier = Modifier.padding(vertical = 4.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    actions.forEach { action ->
                        OutlinedButton(onClick = { onAction(action) }, enabled = enabled) {
                            Text(
                                action.label,
                                color = if (action == ReportAction.DISMISS) Color.Unspecified else MaterialTheme.colorScheme.error
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ReportStatusBadge(status: String, display: String?) {
    val (container, content) = when (status) {
        "OPEN" -> WathbGoldLight to Color(0xFF6B4A00)
        "ACTIONED" -> WathbTealLight to WathbDeepTeal
        else -> MaterialTheme.colorScheme.surfaceVariant to MaterialTheme.colorScheme.onSurfaceVariant
    }
    val label = display ?: when (status) {
        "OPEN" -> "مفتوح"
        "ACTIONED" -> "اتُّخذ إجراء"
        "DISMISSED" -> "مرفوض"
        else -> status
    }
    Tag(label, container, content)
}

@Composable
private fun Tag(text: String, container: Color, content: Color) {
    Surface(shape = MaterialTheme.shapes.small, color = container, contentColor = content) {
        Text(
            text,
            style = MaterialTheme.typography.labelSmall,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
        )
    }
}

@Composable
private fun ResolveReportDialog(
    report: AdminReportResponse,
    action: ReportAction,
    isLoading: Boolean,
    onDismiss: () -> Unit,
    onConfirm: (note: String) -> Unit,
) {
    var note by rememberSaveable { mutableStateOf("") }
    val targetName = report.target?.name?.takeIf { it.isNotBlank() } ?: ReportRules.roleLabel(report.target?.role)
    val body = when (action) {
        ReportAction.DISMISS -> "يُغلق البلاغ دون أي إجراء على الحسابات."
        ReportAction.CANCEL_JOB -> "تُلغى فرصة العمل «${report.job?.title ?: ""}» ويُغلق البلاغ."
        ReportAction.SUSPEND_BUSINESS -> "يُوقف حساب المنشأة «$targetName» ويُغلق البلاغ."
        ReportAction.DEACTIVATE_WORKER -> "يُوقف حساب العامل «$targetName» ويُغلق البلاغ."
    }
    AlertDialog(
        onDismissRequest = { if (!isLoading) onDismiss() },
        title = { Text("${action.label}؟") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(body, style = MaterialTheme.typography.bodyMedium)
                OutlinedTextField(
                    value = note,
                    onValueChange = { note = it },
                    label = { Text("ملاحظة للسجل (اختياري)") },
                    modifier = Modifier.fillMaxWidth(),
                    enabled = !isLoading,
                    maxLines = 3
                )
            }
        },
        confirmButton = {
            TextButton(onClick = { onConfirm(note) }, enabled = !isLoading) {
                Text(
                    action.label,
                    color = if (action == ReportAction.DISMISS) Color.Unspecified else MaterialTheme.colorScheme.error
                )
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss, enabled = !isLoading) { Text("تراجع") }
        }
    )
}
