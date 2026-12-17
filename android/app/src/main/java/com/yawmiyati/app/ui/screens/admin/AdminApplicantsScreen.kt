package com.yawmiyati.app.ui.screens.admin

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.api.JobApplicationResponse
import com.yawmiyati.app.data.api.JobListingResponse
import com.yawmiyati.app.ui.components.EmptyState
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.ui.utils.StatusLabels
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.AdminApplicantsState
import com.yawmiyati.app.viewmodels.AdminApplicantsViewModel
import com.yawmiyati.app.viewmodels.ApplicantActions

/** The admin acts for a business on its opportunity's applicants: its rules, audited, the business told. */
@Composable
fun AdminApplicantsScreen(job: JobListingResponse, onBack: () -> Unit, viewModel: AdminApplicantsViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val busy by viewModel.busy.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var confirming by remember { mutableStateOf<Pair<JobApplicationResponse, String>?>(null) }

    LaunchedEffect(job.id) { viewModel.load(job.id) }
    LaunchedEffect(message) { message?.let { snackbar.showSnackbar(it); viewModel.messageShown() } }

    Scaffold(topBar = { AdminTopBar("المتقدّمون", onBack) }, snackbarHost = { SnackbarHost(snackbar) }) { padding ->
        when (val s = state) {
            is AdminApplicantsState.Loading -> LoadingIndicator(Modifier.padding(padding))
            is AdminApplicantsState.Error -> ErrorMessage(message = s.message, onRetry = { viewModel.load(job.id) })
            is AdminApplicantsState.Success -> LazyColumn(
                modifier = Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                item {
                    Column(Modifier.padding(top = 8.dp)) {
                        Text(job.title, style = MaterialTheme.typography.titleMedium)
                        Text("تقرّر هنا نيابة عن المنشأة، بقواعدها نفسها. يُسجَّل القرار باسمك، وتصل المنشأة إشعارًا.",
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                if (s.applicants.isEmpty()) item { EmptyState(message = "لا توجد طلبات لفرصة العمل هذه بعد") }
                items(s.applicants, key = { it.id }) { app ->
                    Card(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Row(Modifier.fillMaxWidth()) {
                                Text(app.workerName ?: "—", Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
                                Text(StatusLabels.applicationForBusiness(app.status), style = MaterialTheme.typography.labelMedium,
                                    color = MaterialTheme.colorScheme.primary)
                            }
                            app.workerPhone?.takeIf { it.isNotBlank() }?.let {
                                Text(it.toLocalPhone(), style = MaterialTheme.typography.bodySmall)
                            }
                            if (app.coverNote.isNotBlank()) Text(app.coverNote, style = MaterialTheme.typography.bodySmall)
                            Text("تاريخ التقديم: ${formatArabicDate(app.appliedAt.take(10))}", style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                ApplicantActions.forStatus(app.status).forEach { action ->
                                    val label = ApplicantActions.label(action, app.status)
                                    if (action == "offer") Button(enabled = !busy, onClick = { confirming = app to action }) { Text(label) }
                                    else OutlinedButton(enabled = !busy, onClick = { confirming = app to action }) { Text(label) }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    confirming?.let { (app, action) ->
        AlertDialog(
            onDismissRequest = { confirming = null },
            title = { Text(if (action == "offer") "عرض فرصة العمل نيابة عن المنشأة؟" else "رفض الطلب نيابة عن المنشأة؟") },
            text = { Text("${app.workerName ?: "العامل"} · ${job.title}") },
            confirmButton = { TextButton(onClick = { viewModel.act(job.id, app.id, action); confirming = null }) { Text("نعم") } },
            dismissButton = { TextButton(onClick = { confirming = null }) { Text("إلغاء") } }
        )
    }
}
