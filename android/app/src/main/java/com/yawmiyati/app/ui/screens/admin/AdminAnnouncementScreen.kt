package com.yawmiyati.app.ui.screens.admin

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Groups
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.theme.WathbTealLight
import com.yawmiyati.app.ui.theme.inkOn
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.viewmodels.AdminAnnouncementViewModel
import com.yawmiyati.app.viewmodels.AnnouncementAudience
import com.yawmiyati.app.viewmodels.AnnouncementRules

/**
 * «إرسال إشعار»: a title and text, who receives it, how many will, then a confirmation before sending. Each recipient
 * gets it on their phone and in «الإشعارات»; the latest announcements are listed below.
 */
@Composable
fun AdminAnnouncementScreen(onBack: () -> Unit, viewModel: AdminAnnouncementViewModel = viewModel()) {
    val title by viewModel.title.collectAsState()
    val body by viewModel.body.collectAsState()
    val audience by viewModel.audience.collectAsState()
    val phonesText by viewModel.phonesText.collectAsState()
    val preview by viewModel.preview.collectAsState()
    val previewError by viewModel.previewError.collectAsState()
    val history by viewModel.history.collectAsState()
    val sending by viewModel.sending.collectAsState()
    val error by viewModel.error.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    val focus = LocalFocusManager.current
    var confirming by remember { mutableStateOf(false) }

    LaunchedEffect(Unit) { viewModel.loadHistory() }
    LaunchedEffect(message) { message?.let { snackbar.showSnackbar(it); viewModel.messageShown() } }

    Scaffold(
        topBar = { AdminBackBar("إرسال إشعار", onBack) },
        snackbarHost = { SnackbarHost(snackbar) }
    ) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            item { Spacer(Modifier.height(0.dp)) }
            item {
                SectionCard {
                    SectionTitle("الإشعار")
                    FieldLabel("العنوان", title.length, AnnouncementRules.TITLE_LIMIT)
                    OutlinedTextField(
                        value = title,
                        onValueChange = viewModel::setTitle,
                        placeholder = { Text("مثال: نسخة جديدة من وَثْب") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )
                    FieldLabel("النص", body.length, AnnouncementRules.BODY_LIMIT)
                    OutlinedTextField(
                        value = body,
                        onValueChange = viewModel::setBody,
                        modifier = Modifier.fillMaxWidth().heightIn(min = 110.dp)
                    )
                    NoteBox(
                        "يظهر العنوان والنص كما تكتبهما، حتى على شاشة القفل. لا تكتب أرقام هواتف أو مبالغ تخص شخصًا.",
                        WathbGoldLight
                    )
                }
            }
            item {
                SectionCard {
                    SectionTitle("المستلمون")
                    AnnouncementAudience.entries.forEach { option ->
                        AudienceRow(option, selected = option == audience) { viewModel.setAudience(option) }
                    }
                    if (audience == AnnouncementAudience.PHONES) {
                        OutlinedTextField(
                            value = phonesText,
                            onValueChange = viewModel::setPhones,
                            placeholder = { Text("0599123456") },
                            textStyle = LocalTextStyle.current.merge(TextStyle(textDirection = TextDirection.Ltr)),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                            modifier = Modifier.fillMaxWidth().heightIn(min = 90.dp)
                        )
                    }
                }
            }
            item {
                SectionCard {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Icon(Icons.Filled.Groups, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
                        val p = preview
                        when {
                            p != null -> {
                                Text(
                                    "سيصل إلى ${AnnouncementRules.recipientsText(p.recipients)}",
                                    style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold
                                )
                                if (p.recipients == 0) {
                                    Text("— لا أحد", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error)
                                }
                            }
                            previewError != null -> Text(
                                previewError.orEmpty(), style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.error
                            )
                            else -> CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                        }
                    }
                    val unknown = preview?.unknownPhones.orEmpty()
                    if (unknown.isNotEmpty()) {
                        NoteBox(
                            "أرقام غير مسجّلة لعامل أو منشأة، لن يصلها: " + unknown.joinToString("، "),
                            MaterialTheme.colorScheme.errorContainer
                        )
                    }
                    Text(
                        "يصل على الجوال لمن سمح بالإشعارات، ويبقى في «الإشعارات» داخل التطبيق.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    error?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error) }
                    Button(
                        onClick = { focus.clearFocus(); confirming = true },
                        enabled = AnnouncementRules.canSend(title, body, preview?.recipients, sending),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        if (sending) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                        else Text("إرسال الإشعار")
                    }
                }
            }
            item { SectionTitle("آخر الإشعارات") }
            val records = history
            if (records == null) {
                item {
                    Row(Modifier.fillMaxWidth().padding(16.dp), horizontalArrangement = Arrangement.Center) {
                        CircularProgressIndicator()
                    }
                }
            } else {
                if (records.isEmpty()) {
                    item {
                        Text("لم يُرسل أي إشعار بعد.", style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                items(records, key = { it.id }) { record ->
                    Card(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Row(verticalAlignment = Alignment.Top) {
                                Text(record.title, Modifier.weight(1f), style = MaterialTheme.typography.titleSmall,
                                    fontWeight = FontWeight.Bold)
                                AdminBadge(AnnouncementAudience.label(record.audience), MaterialTheme.colorScheme.primary)
                            }
                            Text(record.body, style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 4,
                                overflow = TextOverflow.Ellipsis)
                            Text("${formatArabicDate(record.sentAt)} · ${record.recipients.toArabic()} مستلم",
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
            }
            item { Spacer(Modifier.height(16.dp)) }
        }
    }

    if (confirming) {
        AlertDialog(
            onDismissRequest = { confirming = false },
            title = { Text("إرسال الإشعار؟") },
            text = { Text(AnnouncementRules.confirmMessage(title, preview?.recipients, audience)) },
            confirmButton = { TextButton(onClick = { confirming = false; viewModel.send() }) { Text("إرسال") } },
            dismissButton = { TextButton(onClick = { confirming = false }) { Text("تراجع") } }
        )
    }
}

@Composable
private fun SectionCard(content: @Composable () -> Unit) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) { content() }
    }
}

@Composable
private fun SectionTitle(text: String) {
    Text(text, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
}

@Composable
private fun FieldLabel(label: String, count: Int, limit: Int) {
    Row(Modifier.fillMaxWidth()) {
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant, fontWeight = FontWeight.Medium)
        Text(
            AnnouncementRules.counter(count, limit), style = MaterialTheme.typography.bodySmall,
            color = if (count >= limit) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}

@Composable
private fun AudienceRow(option: AnnouncementAudience, selected: Boolean, onClick: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(if (selected) WathbTealLight else Color.Transparent, RoundedCornerShape(12.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 4.dp, vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        RadioButton(selected = selected, onClick = onClick)
        // On the selected row's light teal, the text takes the ink that reads on it (dark, in both themes).
        val ink = if (selected) inkOn(WathbTealLight, MaterialTheme.colorScheme.surface) else null
        Column(Modifier.weight(1f)) {
            Text(option.label, style = MaterialTheme.typography.bodyLarge, color = ink ?: Color.Unspecified,
                fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal)
            Text(option.detail, style = MaterialTheme.typography.bodySmall,
                color = ink?.copy(alpha = 0.75f) ?: MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** A short note on a coloured background (iOS Note), its text in the ink that reads on it in either theme. */
@Composable
internal fun NoteBox(text: String, background: Color) {
    Surface(color = background, contentColor = inkOn(background, MaterialTheme.colorScheme.surface),
        shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth()) {
        Text(text, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(12.dp))
    }
}

/** A small status label (iOS StatusBadge). */
@Composable
internal fun AdminBadge(text: String, color: Color) {
    Surface(color = color.copy(alpha = 0.12f), shape = MaterialTheme.shapes.small) {
        Text(text, style = MaterialTheme.typography.labelSmall, color = color,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp))
    }
}
