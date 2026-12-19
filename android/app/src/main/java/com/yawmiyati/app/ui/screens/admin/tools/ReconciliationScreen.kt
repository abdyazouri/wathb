package com.yawmiyati.app.ui.screens.admin.tools

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ChevronLeft
import androidx.compose.material.icons.filled.ChevronRight
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.ReconciliationRules
import com.yawmiyati.app.data.api.ReconciliationItem
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.SharedFiles
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.screens.admin.reserve.SectionHeading
import com.yawmiyati.app.ui.theme.WathbTealLight
import com.yawmiyati.app.viewmodels.AdminReconciliationViewModel
import com.yawmiyati.app.viewmodels.Loadable
import kotlinx.coroutines.launch
import java.io.File
import java.time.LocalDate

/**
 * «المطابقة الأسبوعية» (backend reporting/reconciliation.py): per week, what does not match yet, and its CSV to share.
 * «لم يصلني» on a daily payment is settled from «الدفع اليومي» («تم الحل»).
 */
@Composable
fun ReconciliationScreen(onBack: () -> Unit, viewModel: AdminReconciliationViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val week by viewModel.week.collectAsState()
    val downloading by viewModel.downloading.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var file by remember { mutableStateOf<File?>(null) }

    ReserveScaffold(
        title = "المطابقة الأسبوعية", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
        actions = {
            TextButton(enabled = !downloading, onClick = {
                scope.launch {
                    val bytes = viewModel.download() ?: return@launch
                    // A temporary file to share.
                    runCatching { SharedFiles.write(context, ReconciliationRules.FILE_NAME, bytes) }
                        .onSuccess { file = it }
                        .onFailure { viewModel.failed(it.localizedMessage ?: "تعذّر حفظ الملف") }
                }
            }) {
                if (downloading) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                else Icon(Icons.Filled.Download, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                Text("CSV")
            }
        },
        header = {
            item {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = { viewModel.move(-1) }) {
                        Icon(Icons.Filled.ChevronRight, contentDescription = null)
                        Text("السابق")
                    }
                    Spacer(Modifier.weight(1f))
                    (state as? Loadable.Ready)?.data?.let {
                        Text(ReconciliationRules.weekRange(it), style = MaterialTheme.typography.bodyLarge,
                            fontWeight = FontWeight.Medium)
                    }
                    Spacer(Modifier.weight(1f))
                    TextButton(onClick = { viewModel.move(1) },
                        enabled = ReconciliationRules.canGoNext(week, LocalDate.now())) {
                        Text("التالي")
                        Icon(Icons.Filled.ChevronLeft, contentDescription = null)
                    }
                }
            }
        }
    ) { report ->
        item { Muted(ReconciliationRules.thresholdsLine(report)) }
        if (report.total == 0) item { NoteBox(ReconciliationRules.ALL_MATCH, WathbTealLight) }
        ReconciliationRules.sections(report).forEach { (key, rows) ->
            item(key = "heading-$key") { SectionHeading(ReconciliationRules.heading(key, rows.size)) }
            items(rows, key = { "$key-${it.id}" }) { ItemCard(it) }
        }
    }

    file?.let { f ->
        AlertDialog(
            onDismissRequest = { file = null },
            confirmButton = {
                Button(onClick = {
                    file = null
                    runCatching { SharedFiles.shareCsv(context, f) }.onFailure { viewModel.failed(it.localizedMessage ?: "") }
                }) {
                    Icon(Icons.Filled.Share, contentDescription = null, modifier = Modifier.padding(end = 6.dp))
                    Text("مشاركة الملف")
                }
            },
            dismissButton = { TextButton(onClick = { file = null }) { Text("إغلاق") } }
        )
    }
}

@Composable
private fun ItemCard(item: ReconciliationItem) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.Top) {
                Text(item.business?.name ?: "—", Modifier.weight(1f), style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Medium)
                Text(ReconciliationRules.amount(item), style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
            }
            if (item.programme.isNotEmpty()) Muted(item.programme)
            ReconciliationRules.workerLine(item)?.let { Muted(it) }
            Muted(ReconciliationRules.line(item))
            ReconciliationRules.referenceLine(item)?.let { LtrLine(it, MaterialTheme.typography.bodySmall) }
        }
    }
}
