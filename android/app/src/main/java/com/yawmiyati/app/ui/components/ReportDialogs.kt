package com.yawmiyati.app.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.data.moderation.ReportRules
import com.yawmiyati.app.ui.theme.WathbDeepTeal
import com.yawmiyati.app.ui.utils.toArabic

/** What blocking a business means, for the worker («حظر هذه المنشأة؟»). */
const val BLOCK_BUSINESS_EXPLANATION =
    "لن ترى بعد الآن فرص العمل من هذه المنشأة، ولن ترى هي طلباتك.\n" +
    "ستُسحب طلباتك المفتوحة لديها، ويُرفض أي عرض عمل منها ما زال بانتظار ردّك.\n" +
    "المهام التي اتُّفق عليها والأجور تبقى كما هي.\n" +
    "يمكنك إلغاء الحظر من «حسابي ← المحظورون»."

/** What blocking a worker means, for the business (under «لا أريد طلبات من هذا العامل»). */
const val BLOCK_WORKER_EXPLANATION =
    "لن يرى هذا العامل فرص العمل التي تنشرها، ولن ترى طلباته. تُرفض طلباته المفتوحة ويُسحب أي عرض عمل " +
    "أرسلته له ولم يردّ عليه بعد. المهام التي اتُّفق عليها والأجور تبقى كما هي. " +
    "يمكنك إلغاء الحظر من «حسابي ← المحظورون»."

/**
 * «إبلاغ عن هذه الفرصة» / «إبلاغ عن هذا العامل»: one of the reasons (required), an optional note
 * and, for a business, «لا أريد طلبات من هذا العامل».
 */
@Composable
fun ReportDialog(
    title: String,
    isLoading: Boolean,
    error: String?,
    onSend: (reason: String, note: String, block: Boolean) -> Unit,
    onDismiss: () -> Unit,
    offerBlock: Boolean = false,
) {
    var reason by rememberSaveable { mutableStateOf<String?>(null) }
    var note by rememberSaveable { mutableStateOf("") }
    var block by rememberSaveable { mutableStateOf(false) }
    val canSend = ReportRules.canSend(reason, note) && !isLoading

    AlertDialog(
        onDismissRequest = { if (!isLoading) onDismiss() },
        title = { Text(title, style = MaterialTheme.typography.titleMedium) },
        text = {
            Column(
                modifier = Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                Column(Modifier.selectableGroup()) {
                    ReportRules.REASONS.forEach { option ->
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(44.dp)
                                .selectable(
                                    selected = reason == option.value,
                                    enabled = !isLoading,
                                    role = Role.RadioButton,
                                    onClick = { reason = option.value }
                                ),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            RadioButton(selected = reason == option.value, onClick = null, enabled = !isLoading)
                            Text(
                                option.label,
                                style = MaterialTheme.typography.bodyMedium,
                                modifier = Modifier.padding(start = 8.dp)
                            )
                        }
                    }
                }
                OutlinedTextField(
                    value = note,
                    onValueChange = { note = ReportRules.limitNote(it) },
                    label = { Text("ملاحظة (اختياري)") },
                    supportingText = {
                        Text(
                            "${note.length.toArabic()} / ${ReportRules.NOTE_MAX_LENGTH.toArabic()}",
                            modifier = Modifier.fillMaxWidth(),
                            textAlign = TextAlign.End
                        )
                    },
                    minLines = 2,
                    maxLines = 4,
                    enabled = !isLoading,
                    modifier = Modifier.fillMaxWidth()
                )
                if (offerBlock) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .toggleable(
                                value = block,
                                enabled = !isLoading,
                                role = Role.Checkbox,
                                onValueChange = { block = it }
                            ),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Checkbox(checked = block, onCheckedChange = null, enabled = !isLoading)
                        Text(
                            "لا أريد طلبات من هذا العامل",
                            style = MaterialTheme.typography.bodyMedium,
                            modifier = Modifier.padding(start = 8.dp)
                        )
                    }
                    if (block) {
                        Text(
                            BLOCK_WORKER_EXPLANATION,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                }
                if (error != null) {
                    Text(error, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                }
            }
        },
        confirmButton = {
            Button(
                onClick = { reason?.let { onSend(it, note, offerBlock && block) } },
                enabled = canSend,
                colors = ButtonDefaults.buttonColors(containerColor = WathbDeepTeal)
            ) {
                if (isLoading) {
                    CircularProgressIndicator(
                        modifier = Modifier.padding(end = 8.dp).size(16.dp),
                        strokeWidth = 2.dp,
                        color = MaterialTheme.colorScheme.onPrimary
                    )
                }
                Text("إرسال البلاغ")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss, enabled = !isLoading) { Text("إلغاء") }
        }
    )
}

/** «حظر هذه المنشأة؟» on the job details (worker). */
@Composable
fun BlockBusinessDialog(
    isLoading: Boolean,
    error: String?,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = { if (!isLoading) onDismiss() },
        title = { Text("حظر هذه المنشأة؟", style = MaterialTheme.typography.titleMedium) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(BLOCK_BUSINESS_EXPLANATION, style = MaterialTheme.typography.bodyMedium)
                if (error != null) {
                    Text(error, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                }
            }
        },
        confirmButton = {
            Button(
                onClick = onConfirm,
                enabled = !isLoading,
                colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error)
            ) {
                if (isLoading) {
                    CircularProgressIndicator(
                        modifier = Modifier.padding(end = 8.dp).size(16.dp),
                        strokeWidth = 2.dp,
                        color = MaterialTheme.colorScheme.onError
                    )
                }
                Text("حظر")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss, enabled = !isLoading) { Text("إلغاء") }
        }
    )
}
