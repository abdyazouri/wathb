package com.yawmiyati.app.ui.screens.admin.tools

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Undo
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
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
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.admin.SmsRules
import com.yawmiyati.app.data.api.SmsCount
import com.yawmiyati.app.data.api.SmsMessageInfo
import com.yawmiyati.app.data.api.SmsPreview
import com.yawmiyati.app.data.api.SmsSummary
import com.yawmiyati.app.data.admin.FundTone
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.fund.FundButton
import com.yawmiyati.app.ui.screens.admin.fund.FundFormScreen
import com.yawmiyati.app.ui.screens.admin.fund.ToneBadge
import com.yawmiyati.app.ui.screens.admin.programmes.FieldError
import com.yawmiyati.app.ui.screens.admin.reserve.DetailLine
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.screens.admin.reserve.SectionHeading
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.theme.WathbTealLight
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.AdminSmsViewModel
import kotlinx.coroutines.launch

/**
 * «الرسائل النصية»: SMS through HotSMS. The credits, the delivery-report webhook («ربط الويب هوك»), a test SMS to the
 * admin's own phone, a preview that sends nothing ([onPreview]), and the last 50 messages.
 */
@Composable
fun SmsScreen(onBack: () -> Unit, onPreview: () -> Unit, viewModel: AdminSmsViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val messages by viewModel.messages.collectAsState()
    val busy by viewModel.busy.collectAsState()
    val result by viewModel.result.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var confirmTest by remember { mutableStateOf(false) }
    var confirmConnect by remember { mutableStateOf(false) }
    var resending by remember { mutableStateOf<SmsMessageInfo?>(null) }

    ReserveScaffold(
        title = "الرسائل النصية", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
    ) { s ->
        if (!s.enabled) item { NoteBox(s.problem, WathbGoldLight) }
        item { SmsCard { CreditsCard(s) } }
        item {
            SmsCard {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(SmsRules.WEBHOOK_TITLE, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge,
                        fontWeight = FontWeight.Medium)
                    ToneBadge(s.account.webhookDisplay, SmsRules.webhookTone(s.account.webhookState))
                }
                if (s.account.webhookState != "active") Muted(SmsRules.NO_WEBHOOK)
                FundButton("ربط الويب هوك", loading = busy == "connect", enabled = s.canConnectWebhook && busy == null) {
                    confirmConnect = true
                }
                if (!s.canConnectWebhook) Muted(SmsRules.CONNECT_NEEDS)
            }
        }
        item {
            SmsCard {
                FundButton("رسالة تجريبية لرقمي", loading = busy == "test", enabled = s.enabled && busy == null) {
                    confirmTest = true
                }
                TextButton(onClick = onPreview, enabled = s.configured, modifier = Modifier.fillMaxWidth()) {
                    Icon(Icons.Filled.Visibility, contentDescription = null, modifier = Modifier.padding(end = 6.dp))
                    Text(SmsRules.PREVIEW_TITLE)
                }
                result?.let {
                    NoteBox(it.text, if (it.ok) WathbTealLight else MaterialTheme.colorScheme.errorContainer)
                }
            }
        }
        item { SmsCard { CountsCard(s) } }
        item { SectionHeading("آخر الرسائل") }
        when (val list = messages) {
            null -> item {
                Row(Modifier.fillMaxWidth().padding(16.dp), horizontalArrangement = Arrangement.Center) {
                    CircularProgressIndicator()
                }
            }
            else -> {
                if (list.isEmpty()) item { Muted("لا رسائل بعد.") }
                items(list, key = { "sms-${it.id}" }) { m ->
                    MessageCard(m, resendEnabled = busy == null, onResend = { resending = m })
                }
            }
        }
    }

    if (confirmTest) {
        ConfirmDialog(SmsRules.TEST_TITLE, SmsRules.TEST_MESSAGE, "إرسال", onDismiss = { confirmTest = false }) {
            viewModel.sendTest()
        }
    }
    if (confirmConnect) {
        ConfirmDialog(SmsRules.CONNECT_TITLE, SmsRules.CONNECT_MESSAGE, "ربط", onDismiss = { confirmConnect = false }) {
            viewModel.connect()
        }
    }
    resending?.let { m ->
        ConfirmDialog(SmsRules.resendTitle(m), SmsRules.resendMessage(m), SmsRules.resendButton(m),
            onDismiss = { resending = null }) { viewModel.resend(m) }
    }
}

@Composable
private fun SmsCard(content: @Composable ColumnScope.() -> Unit) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp), content = content)
    }
}

/** «الرصيد»: the credits (red when low), the account's error, the sender, wage reminders and the phone codes' cap. */
@Composable
private fun CreditsCard(s: SmsSummary) {
    Text("الرصيد", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium,
        color = MaterialTheme.colorScheme.onSurfaceVariant)
    if (s.configured) {
        Text(SmsRules.credits(s), style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold,
            color = if (s.account.creditsLow) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
        if (s.account.creditsLow) {
            Text(SmsRules.lowCreditLine(s), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
        }
    } else {
        Text(SmsRules.NOT_CONFIGURED, style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    if (s.account.error.isNotEmpty()) NoteBox(s.account.error, MaterialTheme.colorScheme.errorContainer)
    Muted(SmsRules.senderLine(s))
    Muted(SmsRules.remindersLine(s))
    s.phoneCodes?.let { c ->
        val full = SmsRules.codesFull(c)
        Muted(SmsRules.codesLine(c), bold = full, color = if (full) MaterialTheme.colorScheme.error else null)
    }
}

/** «آخر ٧ أيام»: a badge per state and per delivery report that was counted. */
@Composable
private fun CountsCard(s: SmsSummary) {
    Text("آخر ٧ أيام", style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
    CountBadges(SmsRules.shownCounts(s.last7Days.states)) { SmsRules.stateTone(it.state.orEmpty()) }
    CountBadges(SmsRules.shownCounts(s.last7Days.deliveries)) { SmsRules.deliveryTone(it.status.orEmpty()) }
    if (SmsRules.noneIn7Days(s)) Muted("لا رسائل.")
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CountBadges(counts: List<SmsCount>, tone: (SmsCount) -> FundTone) {
    if (counts.isEmpty()) return
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        counts.forEach { ToneBadge(SmsRules.countBadge(it), tone(it)) }
    }
}

@Composable
private fun MessageCard(m: SmsMessageInfo, resendEnabled: Boolean, onResend: () -> Unit) {
    SmsCard {
        Row(verticalAlignment = Alignment.Top) {
            Text(m.purposeDisplay, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge,
                fontWeight = FontWeight.Medium)
            ToneBadge(m.stateDisplay, SmsRules.stateTone(m.state))
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(m.phone.toLocalPhone(), style = MaterialTheme.typography.bodySmall.ltr(),
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.weight(1f))
            if (m.deliveryStatus.isNotEmpty()) ToneBadge(m.deliveryDisplay, SmsRules.deliveryTone(m.deliveryStatus))
            else if (SmsRules.showsNoReport(m)) Muted(SmsRules.NO_REPORT_YET)
        }
        if (m.lastError.isNotEmpty()) {
            NoteBox(m.lastError, if (m.state == "UNKNOWN") WathbGoldLight else MaterialTheme.colorScheme.errorContainer)
        }
        if (m.resendOf != null) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.AutoMirrored.Filled.Undo, contentDescription = null, Modifier.size(14.dp).padding(end = 2.dp),
                    tint = MaterialTheme.colorScheme.onSurfaceVariant)
                Muted(SmsRules.RESENT_LABEL)
            }
        }
        if (m.canResend == true) {
            TextButton(onClick = onResend, enabled = resendEnabled) {
                Icon(Icons.Filled.Refresh, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                Text("إعادة الإرسال")
            }
        }
        Muted(formatArabicDate(m.createdAt))
    }
}

@Composable
private fun ConfirmDialog(title: String, text: String, confirm: String, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = { Text(text) },
        confirmButton = { TextButton(onClick = { onDismiss(); onConfirm() }) { Text(confirm) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("تراجع") } }
    )
}

/** «معاينة بدون إرسال»: HotSMS's segments and cost for a text to the admin's own number. Nothing is sent. */
@Composable
fun SmsPreviewScreen(onBack: () -> Unit) {
    val repository = remember { AdminToolsRepository() }
    var text by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var preview by remember { mutableStateOf<SmsPreview?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    fun run() {
        busy = true; error = null; preview = null
        scope.launch {
            when (val r = repository.previewSms(text.trim())) {
                is AdminResult.Success -> preview = r.data
                is AdminResult.Error -> error = r.message
            }
            busy = false
        }
    }

    FundFormScreen(SmsRules.PREVIEW_TITLE, onBack = onBack) {
        Muted(SmsRules.PREVIEW_INTRO)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("النص", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            Muted(SmsRules.lengthLine(text),
                color = if (SmsRules.length(text) > SmsRules.ONE_SMS) MaterialTheme.colorScheme.error else null)
        }
        OutlinedTextField(value = text, onValueChange = { text = it }, minLines = 4, modifier = Modifier.fillMaxWidth())
        FieldError(error)
        FundButton("معاينة", loading = busy, enabled = text.isNotBlank(), onClick = ::run)
        preview?.let { p ->
            SmsCard {
                DetailLine("الأحرف", p.characters.toArabic())
                DetailLine("الأجزاء", SmsRules.loose(p.segments))
                DetailLine("التكلفة", SmsRules.loose(p.cost))
                DetailLine("يمكن الإرسال", SmsRules.loose(p.canSend))
            }
        }
    }
}
