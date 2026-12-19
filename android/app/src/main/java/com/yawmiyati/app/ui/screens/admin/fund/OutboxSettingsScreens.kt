package com.yawmiyati.app.ui.screens.admin.fund

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material3.Card
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.AdminFundRepository
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.FundSettingsRules
import com.yawmiyati.app.data.admin.OutboxRules
import com.yawmiyati.app.data.api.FundOutboxEmail
import com.yawmiyati.app.data.api.FundSettingsData
import com.yawmiyati.app.data.api.TestEmailResult
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.screens.admin.AdminBackBar
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.programmes.FieldError
import com.yawmiyati.app.ui.screens.admin.reserve.DetailLine
import com.yawmiyati.app.ui.screens.admin.reserve.EmptyLine
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.theme.WathbTealLight
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.viewmodels.FundOutboxViewModel
import com.yawmiyati.app.viewmodels.FundSettingsViewModel
import kotlinx.coroutines.launch

// ── «البريد الصادر» ──

@Composable
internal fun OutboxScreen(onBack: () -> Unit, onOpen: (FundRoute) -> Unit, viewModel: FundOutboxViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    ReserveScaffold(
        title = "البريد الصادر", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
        actions = {
            TextButton(onClick = { onOpen(FundRoute.TestEmail()) }) {
                Icon(Icons.AutoMirrored.Filled.Send, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                Text("رسالة تجريبية")
            }
        }
    ) { data ->
        OutboxRules.banner(data.sending)?.let { item { NoteBox(it, WathbGoldLight) } }
        if (data.emails.isEmpty()) item { EmptyLine("لا رسائل بعد.") }
        items(data.emails, key = { "email-${it.id}" }) { e ->
            Card(onClick = { onOpen(FundRoute.OutboxEmail(e)) }, modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(e.subject, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
                        e.statusDisplay?.let { ToneBadge(it, OutboxRules.tone(e.status)) }
                    }
                    Muted(e.toEmail)
                    Muted(formatArabicDate(e.createdAt))
                }
            }
        }
    }
}

/** One email as the donor gets it (the reference code is masked here), its sending status and «إرسال مرة أخرى». */
@Composable
internal fun OutboxEmailScreen(initial: FundOutboxEmail, onBack: () -> Unit) {
    val repository = remember(initial) { AdminFundRepository() }
    var email by remember(initial) { mutableStateOf(initial) }
    var busy by remember(initial) { mutableStateOf(false) }
    val snackbar = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()

    fun resend() {
        busy = true
        scope.launch {
            val text = when (val r = repository.resendOutboxEmail(email.id)) {
                is AdminResult.Success -> { email = r.data; OutboxRules.resendMessage(r.data) }
                is AdminResult.Error -> r.message
            }
            busy = false
            if (text.isNotBlank()) snackbar.showSnackbar(text)
        }
    }

    Scaffold(topBar = { AdminBackBar("رسالة", onBack) }, snackbarHost = { SnackbarHost(snackbar) }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            val status = email.status
            if (status != null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Row(Modifier.weight(1f)) { ToneBadge(email.statusDisplay ?: status, OutboxRules.tone(status)) }
                    OutboxRules.attemptsLine(email)?.let { Muted(it) }
                }
                OutboxRules.statusNote(email)?.let { note ->
                    NoteBox(note, if (status == "SENT") WathbTealLight else WathbGoldLight)
                }
                email.lastError?.takeIf { it.isNotEmpty() }?.let { NoteBox(it, MaterialTheme.colorScheme.errorContainer) }
                if (OutboxRules.showsResend(email)) FundButton("إرسال مرة أخرى", loading = busy, onClick = ::resend)
            } else {
                NoteBox(OutboxRules.NEVER_SENT, WathbGoldLight)
            }
            DetailLine("إلى", email.toEmail)
            Text(email.subject, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            SelectionContainer { Text(email.body, style = MaterialTheme.typography.bodyMedium) }
        }
    }
}

/** «رسالة تجريبية»: a short email to an address the admin types; the provider's answer in plain Arabic. */
@Composable
internal fun TestEmailScreen(nonce: Long, onBack: () -> Unit) {
    val repository = remember(nonce) { AdminFundRepository() }
    var to by remember(nonce) { mutableStateOf("") }
    var busy by remember(nonce) { mutableStateOf(false) }
    var result by remember(nonce) { mutableStateOf<TestEmailResult?>(null) }
    var error by remember(nonce) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    fun send() {
        busy = true; error = null; result = null
        scope.launch {
            when (val r = repository.sendTestEmail(to.trim())) {
                is AdminResult.Success -> result = r.data
                is AdminResult.Error -> error = r.message
            }
            busy = false
        }
    }

    FundFormScreen("رسالة تجريبية", onBack, busy) {
        Text(OutboxRules.TEST_INTRO, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        OutlinedTextField(to, { to = it }, label = { Text("إلى") }, singleLine = true, textStyle = latinFieldTextStyle(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email), modifier = Modifier.fillMaxWidth())
        FieldError(error)
        FundButton("إرسال", loading = busy, enabled = to.isNotBlank(), onClick = ::send)
        result?.let { r ->
            NoteBox(r.message, if (r.ok) WathbTealLight else MaterialTheme.colorScheme.errorContainer)
            if (r.providerAnswer.isNotEmpty()) DetailLine("ردّ المزوّد", r.providerAnswer)
        }
    }
}

// ── «الإعدادات» ──

@Composable
internal fun FundSettingsScreen(onBack: () -> Unit, viewModel: FundSettingsViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    ReserveScaffold(
        title = "إعدادات الصندوق", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
    ) { saved ->
        item(key = "settings") { SettingsForm(saved, viewModel) }
    }
}

@Composable
private fun SettingsForm(saved: FundSettingsData, viewModel: FundSettingsViewModel) {
    var settings by remember(saved) { mutableStateOf(saved) }
    var rate by remember(saved) { mutableStateOf(saved.estimatedRateAgorot.toArabic()) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Stepper(FundSettingsRules.feeLine(settings.feePercent), settings.feePercent, FundSettingsRules.FEE_RANGE) {
            settings = settings.copy(feePercent = it)
        }
        Muted(FundSettingsRules.FEE_NOTE)
        Stepper(FundSettingsRules.fallbackLine(settings.fallbackHours), settings.fallbackHours, FundSettingsRules.FALLBACK_RANGE) {
            settings = settings.copy(fallbackHours = it)
        }
        Muted(FundSettingsRules.FALLBACK_NOTE)
        OutlinedTextField(
            rate, { rate = it; settings = settings.copy(estimatedRateAgorot = FundSettingsRules.agorot(it)) },
            label = { Text("سعر الصرف التقديري (أغورة لكل وحدة من عملة الحملة)") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth()
        )
        Muted(FundSettingsRules.rateNote(settings.estimatedRateAgorot))
        FieldError(error)
        FundButton("حفظ", loading = busy, enabled = settings != saved) {
            busy = true
            scope.launch {
                val (_, failure) = viewModel.save(settings)
                error = failure
                busy = false
            }
        }
    }
}

/** A value with − and + within [range] (iOS Stepper). */
@Composable
private fun Stepper(label: String, value: Int, range: IntRange, onChange: (Int) -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
        IconButton(onClick = { onChange(value - 1) }, enabled = value > range.first) {
            Icon(Icons.Filled.Remove, contentDescription = "أقل")
        }
        IconButton(onClick = { onChange(value + 1) }, enabled = value < range.last) {
            Icon(Icons.Filled.Add, contentDescription = "أكثر")
        }
    }
}
