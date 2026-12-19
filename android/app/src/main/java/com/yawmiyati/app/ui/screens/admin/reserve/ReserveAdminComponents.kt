package com.yawmiyati.app.ui.screens.admin.reserve

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.data.admin.ReserveAdmin
import com.yawmiyati.app.ui.components.Refreshable
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.screens.admin.AdminBackBar
import com.yawmiyati.app.viewmodels.Loadable
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * A screen of «الرصيد المحجوز»: the back bar, pull to refresh, the [header] (always shown), then the data, the loading
 * (with «الخادم يستيقظ…» after a few seconds) or the error with «إعادة المحاولة».
 */
@Composable
internal fun <T> ReserveScaffold(
    title: String,
    onBack: () -> Unit,
    state: Loadable<T>,
    snackbar: SnackbarHostState,
    message: String?,
    onMessageShown: () -> Unit,
    onRefresh: () -> Unit,
    actions: @Composable RowScope.() -> Unit = {},
    header: LazyListScope.() -> Unit = {},
    content: LazyListScope.(T) -> Unit,
) {
    LaunchedEffect(Unit) { onRefresh() }  // each time the screen opens (iOS .task)
    LaunchedEffect(message) { message?.let { snackbar.showSnackbar(it); onMessageShown() } }
    Scaffold(
        topBar = { AdminBackBar(title, onBack, actions) },
        snackbarHost = { SnackbarHost(snackbar) }
    ) { padding ->
        Refreshable(isRefreshing = false, onRefresh = onRefresh, modifier = Modifier.padding(padding)) {
            LazyColumn(
                modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                item { Spacer(Modifier.height(4.dp)) }
                header()
                when (state) {
                    is Loadable.Loading -> item { WakingLoading() }
                    is Loadable.Failed -> item {
                        Column(
                            Modifier.fillMaxWidth().padding(vertical = 48.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(16.dp)
                        ) {
                            Text(state.message, style = MaterialTheme.typography.bodyLarge,
                                color = MaterialTheme.colorScheme.error, textAlign = TextAlign.Center)
                            Button(onClick = onRefresh) { Text("إعادة المحاولة") }
                        }
                    }
                    is Loadable.Ready -> content(state.data)
                }
                item { Spacer(Modifier.height(16.dp)) }
            }
        }
    }
}

/** The spinner; after 4 seconds «الخادم يستيقظ، قد يستغرق ذلك دقيقة…». */
@Composable
internal fun WakingLoading() {
    var slow by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { delay(4_000); slow = true }
    Column(
        Modifier.fillMaxWidth().heightIn(min = 260.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(14.dp, Alignment.CenterVertically)
    ) {
        CircularProgressIndicator()
        if (slow) {
            Text("الخادم يستيقظ، قد يستغرق ذلك دقيقة…", style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
        }
    }
}

/** An empty list's sentence. */
@Composable
internal fun EmptyLine(text: String) {
    Text(
        text, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
        textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth().padding(vertical = 32.dp)
    )
}

@Composable
internal fun SectionHeading(title: String) {
    Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold,
        modifier = Modifier.padding(top = 4.dp))
}

@Composable
internal fun Muted(text: String, bold: Boolean = false, color: androidx.compose.ui.graphics.Color? = null) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = color ?: MaterialTheme.colorScheme.onSurfaceVariant,
        fontWeight = if (bold) FontWeight.Bold else null)
}

/** A label and a value, with a copy button: «نُسخ: …». */
@Composable
internal fun CopyRow(label: String, value: String, copy: String, onCopied: (String) -> Unit) {
    val clipboard = LocalClipboardManager.current
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
        }
        IconButton(onClick = { clipboard.setText(AnnotatedString(copy)); onCopied("نُسخ: $copy") }) {
            Icon(Icons.Filled.ContentCopy, contentDescription = "نسخ $label")
        }
    }
}

/** A label and a value on one line (iOS DetailRow). */
@Composable
internal fun DetailLine(label: String, value: String) {
    Row(Modifier.fillMaxWidth()) {
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
    }
}

/** A choice among [options] (value to label), as a field that opens a menu. */
@Composable
internal fun MenuField(
    label: String,
    selection: String,
    options: List<Pair<String, String>>,
    onSelect: (String) -> Unit,
    enabled: Boolean = true,
    placeholder: String = "",
) {
    var expanded by remember { mutableStateOf(false) }
    Box(Modifier.fillMaxWidth()) {
        OutlinedTextField(
            value = options.firstOrNull { it.first == selection }?.second.orEmpty(),
            onValueChange = {},
            readOnly = true,
            enabled = enabled,
            label = { Text(label) },
            placeholder = if (placeholder.isEmpty()) null else { { Text(placeholder) } },
            trailingIcon = { Icon(Icons.Filled.ArrowDropDown, contentDescription = null) },
            modifier = Modifier.fillMaxWidth()
        )
        Box(Modifier.matchParentSize().clickable(enabled = enabled) { expanded = true })
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            options.forEach { (value, text) ->
                DropdownMenuItem(text = { Text(text) }, onClick = { onSelect(value); expanded = false })
            }
        }
    }
}

/** An amount in shekels as typed («٢٫٥»): the value stays as typed; ReserveAdmin.agorot reads it. */
@Composable
internal fun ShekelField(label: String, value: String, enabled: Boolean = true, onChange: (String) -> Unit) {
    OutlinedTextField(
        value = value, onValueChange = onChange, label = { Text(label) }, singleLine = true, enabled = enabled,
        suffix = { Text("₪") },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
        modifier = Modifier.fillMaxWidth()
    )
}

/**
 * A transfer number and its fee (and, for a refund, the destination wallet when none is known): iOS ReferenceFeeSheet.
 * byCode: a payout sent through Jawwal Pay's transfer code: the number is optional and there is no fee field.
 * [onSave] returns the error to show, or null when done (the dialog then closes).
 */
@Composable
internal fun ReferenceFeeDialog(
    title: String,
    subtitle: String,
    onDismiss: () -> Unit,
    feeNote: String = "",
    feeLabel: String = "رسوم التحويل (إن وُجدت)",
    askDestination: Boolean = false,
    byCode: Boolean = false,
    onSave: suspend (reference: String, fee: Long, destination: String?) -> String?,
) {
    var reference by remember { mutableStateOf("") }
    var fee by remember { mutableStateOf("") }
    var destination by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text(title) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(subtitle, style = MaterialTheme.typography.bodyLarge)
                OutlinedTextField(
                    value = reference, onValueChange = { reference = it },
                    label = { Text(if (byCode) ReserveAdmin.USSD_REFERENCE_LABEL else "رقم التحويل") },
                    singleLine = true, textStyle = latinFieldTextStyle(), modifier = Modifier.fillMaxWidth()
                )
                if (byCode) Muted(ReserveAdmin.USSD_MARK_NOTE)
                else {
                    ShekelField(feeLabel, fee) { fee = it }
                    if (feeNote.isNotEmpty()) Muted(feeNote)
                }
                if (askDestination) {
                    OutlinedTextField(
                        value = destination, onValueChange = { destination = it }, label = { Text("رقم المحفظة") },
                        singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                        modifier = Modifier.fillMaxWidth()
                    )
                }
                error?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = {
            TextButton(
                enabled = !busy && (byCode || reference.isNotBlank()),
                onClick = {
                    val agorot = ReserveAdmin.fee(fee)
                    if (agorot == null) { error = ReserveAdmin.FEE_FORMAT_ERROR; return@TextButton }
                    busy = true
                    scope.launch {
                        val failure = onSave(reference.trim(), agorot,
                            if (destination.isBlank()) null else ReserveAdmin.wallet(destination))
                        busy = false
                        if (failure == null) onDismiss() else error = failure
                    }
                }
            ) { if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("حفظ") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("إلغاء") } }
    )
}

/**
 * A required note, with an optional choice (iOS NotesSheet): «ملاحظات (مطلوبة)». [onConfirm] returns the error to show,
 * or null when done.
 */
@Composable
internal fun NotesDialog(
    title: String,
    message: String,
    onDismiss: () -> Unit,
    subtitle: String? = null,
    choices: List<Pair<String, String>> = emptyList(),
    onConfirm: suspend (choice: String, notes: String) -> String?,
) {
    var choice by remember { mutableStateOf(choices.firstOrNull()?.first.orEmpty()) }
    var notes by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text(title) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                subtitle?.let { Text(it, style = MaterialTheme.typography.bodyLarge) }
                Text(message, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (choices.isNotEmpty()) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        choices.forEach { (value, label) ->
                            FilterChip(selected = choice == value, onClick = { choice = value }, label = { Text(label) })
                        }
                    }
                }
                OutlinedTextField(
                    value = notes, onValueChange = { notes = it }, label = { Text("ملاحظات (مطلوبة)") },
                    modifier = Modifier.fillMaxWidth()
                )
                Muted(ReserveAdmin.NOTES_HINT)
                error?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = {
            TextButton(
                enabled = !busy && notes.isNotBlank(),
                onClick = {
                    busy = true
                    scope.launch {
                        val failure = onConfirm(choice, notes.trim())
                        busy = false
                        if (failure == null) onDismiss() else error = failure
                    }
                }
            ) { if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("تأكيد") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("إلغاء") } }
    )
}
