package com.yawmiyati.app.ui.screens.admin.fund

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Message
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Phone
import androidx.compose.material.icons.filled.RemoveCircleOutline
import androidx.compose.material.icons.filled.Schedule
import androidx.compose.material.icons.filled.Share
import androidx.compose.material.icons.filled.SmsFailed
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.DailyRules
import com.yawmiyati.app.data.api.BusinessDayInfo
import com.yawmiyati.app.data.api.DailyWorker
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.screens.admin.reserve.DetailLine
import com.yawmiyati.app.ui.screens.admin.reserve.EmptyLine
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.NotesDialog
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.DailyPaymentsViewModel
import kotlinx.coroutines.launch
import java.io.File

/**
 * «الدفع اليومي»: the fund pays each business its share day by day, once every worker it employed that day under the
 * programme has confirmed receiving the full wage (or was marked absent). The admin pays from Wathb's wallet to the
 * business owner's «محفظة استلام الدعم» and records the transfer reference here.
 */
@Composable
internal fun DailyPaymentsScreen(programmeId: Int?, onBack: () -> Unit) {
    val viewModel: DailyPaymentsViewModel =
        viewModel(key = "fund-daily-${programmeId ?: "all"}") { DailyPaymentsViewModel(programmeId) }
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val downloading by viewModel.downloading.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var paying by remember { mutableStateOf<BusinessDayInfo?>(null) }
    var absent by remember { mutableStateOf<DailyWorker?>(null) }
    var resolving by remember { mutableStateOf<BusinessDayInfo?>(null) }
    var file by remember { mutableStateOf<File?>(null) }

    ReserveScaffold(
        title = "الدفع اليومي", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
        actions = {
            IconButton(enabled = !downloading, onClick = {
                scope.launch {
                    val bytes = viewModel.download() ?: return@launch
                    // A temporary file to share (it holds wallets: never kept in the app's files).
                    runCatching { writeDailyFile(context, bytes) }
                        .onSuccess { file = it }
                        .onFailure { viewModel.failed(it.localizedMessage ?: "تعذّر حفظ الملف") }
                }
            }) {
                if (downloading) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                else Icon(Icons.Filled.Download, contentDescription = "ملف الدفع")
            }
        }
    ) { groups ->
        if (groups.isEmpty()) item { EmptyLine(DailyRules.EMPTY) }
        groups.forEach { group ->
            item(key = "date-${group.date}") {
                Text(formatArabicDate(group.date), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold,
                    modifier = Modifier.padding(top = 6.dp))
            }
            items(group.days, key = { "day-${it.key}" }) { d ->
                DayCard(
                    d, context,
                    onPay = { paying = d },
                    onResolve = { resolving = d },
                    onAbsent = { absent = it },
                )
            }
        }
    }

    paying?.let { d ->
        PayDialog(d, onDismiss = { paying = null }) { reference -> viewModel.pay(d, reference) }
    }
    absent?.let { w ->
        AlertDialog(
            onDismissRequest = { absent = null },
            title = { Text("تسجيل غياب") },
            text = { Text(DailyRules.absentMessage(w)) },
            confirmButton = {
                TextButton(onClick = { absent = null; viewModel.markAbsent(w) }) {
                    Text("غائب", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = { TextButton(onClick = { absent = null }) { Text("تراجع") } }
        )
    }
    resolving?.let { d ->
        NotesDialog(
            title = "تم الحل", message = DailyRules.RESOLVE_MESSAGE, subtitle = DailyRules.resolveSubtitle(d),
            onDismiss = { resolving = null }
        ) { _, notes -> viewModel.resolve(d, notes) }
    }
    file?.let { f ->
        AlertDialog(
            onDismissRequest = { file = null },
            text = { Text(DailyRules.FILE_NOTE, textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth()) },
            confirmButton = {
                Button(onClick = {
                    file = null
                    runCatching { shareDailyFile(context, f) }.onFailure { viewModel.failed(it.localizedMessage ?: "") }
                }) {
                    Icon(Icons.Filled.Share, contentDescription = null, modifier = Modifier.padding(end = 6.dp))
                    Text("مشاركة الملف")
                }
            },
            dismissButton = { TextButton(onClick = { file = null }) { Text("إغلاق") } }
        )
    }
}

/** The CSV in the cache (shared through the FileProvider; the cache is never backed up). */
private fun writeDailyFile(context: Context, bytes: ByteArray): File {
    val dir = File(context.cacheDir, "shared").apply { mkdirs() }
    return File(dir, DailyRules.FILE_NAME).apply { writeBytes(bytes) }
}

private fun shareDailyFile(context: Context, file: File) {
    val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", file)
    val send = Intent(Intent.ACTION_SEND).apply {
        type = "text/csv"
        putExtra(Intent.EXTRA_STREAM, uri)
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    context.startActivity(Intent.createChooser(send, "مشاركة الملف"))
}

@Composable
private fun DayCard(
    d: BusinessDayInfo,
    context: Context,
    onPay: () -> Unit,
    onResolve: () -> Unit,
    onAbsent: (DailyWorker) -> Unit,
) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.Top) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(d.business.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
                    Muted(d.programme.name)
                }
                ToneBadge(d.stateDisplay, DailyRules.tone(d.state))
            }
            val payment = d.payment
            if (d.state == "READY") {
                DetailLine("المبلغ", DailyRules.amountLine(d))
                val wallet = d.wallet
                if (wallet != null) DetailLine("المحفظة", DailyRules.walletLine(wallet))
                else Text(DailyRules.NO_WALLET, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                d.blockedReason?.let {
                    Text(it, style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.Medium,
                        color = MaterialTheme.colorScheme.error)
                }
                Button(onClick = onPay, enabled = DailyRules.canPay(d), modifier = Modifier.fillMaxWidth()) { Text("تسجيل الدفع") }
            } else if (payment != null) {
                DetailLine("دُفع", DailyRules.paidLine(d, payment))
                val status = payment.businessStatus
                val label = payment.businessStatusDisplay
                if (status != null && label != null) ToneBadge(label, DailyRules.answerTone(status))
                val resolved = DailyRules.resolvedLine(payment)
                if (resolved != null) Muted(resolved)
                else if (payment.canResolve) TextButton(onClick = onResolve) { Text("تم الحل", fontWeight = FontWeight.Medium) }
            } else if (d.state == "HELD") {
                Text(DailyRules.HELD, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
            d.workers.forEach { w -> WorkerRow(d, w, context) { onAbsent(w) } }
        }
    }
}

@Composable
private fun WorkerRow(d: BusinessDayInfo, w: DailyWorker, context: Context, onAbsent: () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Icon(
                when (w.status) {
                    "CONFIRMED" -> Icons.Filled.CheckCircle
                    "ABSENT" -> Icons.Filled.RemoveCircleOutline
                    else -> Icons.Filled.Schedule
                },
                contentDescription = null, modifier = Modifier.size(18.dp),
                tint = if (w.status == "CONFIRMED") MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
            )
            Text(DailyRules.workerName(w), Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
            Muted(w.statusDisplay)
        }
        w.reminderSms?.let { sms ->
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                val color = if (sms.failed) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant
                Icon(if (sms.failed) Icons.Filled.SmsFailed else Icons.AutoMirrored.Filled.Message, contentDescription = null,
                    modifier = Modifier.size(14.dp), tint = color)
                Muted(sms.display, bold = sms.failed, color = color)
            }
        }
        w.call?.let { call ->
            TextButton(onClick = {
                runCatching { context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:${call.phone.toLocalPhone()}"))) }
            }) {
                Icon(Icons.Filled.Phone, contentDescription = null, modifier = Modifier.size(16.dp).padding(end = 2.dp))
                Text(DailyRules.callLine(call), style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.Medium)
            }
        }
        if (DailyRules.canMarkAbsent(d, w)) {
            TextButton(onClick = onAbsent) {
                Text("غائب (على قول المنشأة)", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

/** «تسجيل الدفع»: the transfer reference for a ready day (iOS DailyPaySheet). [onPay] returns the error, or null. */
@Composable
private fun PayDialog(day: BusinessDayInfo, onDismiss: () -> Unit, onPay: suspend (String) -> String?) {
    var reference by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text("تسجيل الدفع") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(DailyRules.payTitle(day), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                Muted(DailyRules.payDay(day))
                day.wallet?.let { DetailLine("إلى المحفظة", DailyRules.walletLine(it)) }
                Text(DailyRules.PAY_NOTE, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                OutlinedTextField(reference, { reference = it }, label = { Text("رقم التحويل") }, singleLine = true,
                    textStyle = latinFieldTextStyle(), modifier = Modifier.fillMaxWidth())
                error?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = {
            TextButton(enabled = !busy && reference.isNotBlank(), onClick = {
                busy = true
                scope.launch {
                    val failure = onPay(reference)
                    busy = false
                    if (failure == null) onDismiss() else error = failure
                }
            }) { if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("تسجيل الدفع") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("إلغاء") } }
    )
}
