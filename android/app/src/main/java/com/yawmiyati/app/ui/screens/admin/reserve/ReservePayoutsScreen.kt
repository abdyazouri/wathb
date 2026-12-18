package com.yawmiyati.app.ui.screens.admin.reserve

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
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
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.PayoutButton
import com.yawmiyati.app.data.admin.ReserveAdmin
import com.yawmiyati.app.data.admin.ReserveAdminTexts
import com.yawmiyati.app.data.admin.ReserveSection
import com.yawmiyati.app.data.api.ReservePayout
import com.yawmiyati.app.data.api.ServerAction
import com.yawmiyati.app.data.programmes.ReserveFormat
import com.yawmiyati.app.ui.screens.admin.AdminBadge
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabicNumerals
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.ReservePayoutsViewModel
import kotlinx.coroutines.launch

/**
 * «الأجور المستحقة»: the wages to send in full from the merchant wallet (manual mode), each with its number recorded;
 * a transfer that did not arrive; the decision on a day held by a dispute; and the provider buttons the server offers
 * (one payout, or all at once), each after the server's confirmation.
 */
@Composable
fun ReservePayoutsScreen(onBack: () -> Unit, viewModel: ReservePayoutsViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val sent by viewModel.sent.collectAsState()
    val message by viewModel.message.collectAsState()
    val rules by ReserveAdminTexts.rules.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val copied: (String) -> Unit = { text -> scope.launch { snackbar.showSnackbar(text) } }
    var sending by remember { mutableStateOf<ReservePayout?>(null) }
    var failing by remember { mutableStateOf<ReservePayout?>(null) }
    var deciding by remember { mutableStateOf<ReservePayout?>(null) }
    /** A provider button waiting for its confirmation: the payout (null for a batch) and the action. */
    var confirming by remember { mutableStateOf<Pair<ReservePayout?, ServerAction>?>(null) }

    ReserveScaffold(
        title = ReserveSection.PAYOUTS.title,
        onBack = onBack,
        state = state,
        snackbar = snackbar,
        message = message,
        onMessageShown = viewModel::messageShown,
        onRefresh = viewModel::load,
        header = {
            item {
                SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                    listOf(false to "للتحويل", true to "حُوِّلت").forEachIndexed { i, (value, label) ->
                        SegmentedButton(
                            selected = sent == value,
                            onClick = { viewModel.setSent(value) },
                            shape = SegmentedButtonDefaults.itemShape(i, 2)
                        ) { Text(label) }
                    }
                }
            }
            items(ReserveAdmin.batchActions(sent, rules), key = { "batch-" + it.key }) { action ->
                Button(onClick = { confirming = null to action }, modifier = Modifier.fillMaxWidth()) { Text(action.label) }
            }
        }
    ) { rows ->
        if (rows.isEmpty()) item { EmptyLine(ReserveAdmin.emptyPayouts(sent)) }
        items(rows, key = { it.id }) { p ->
            PayoutCard(
                p,
                onCopied = copied,
                onAction = { confirming = p to it },
                onButton = { button ->
                    when (button) {
                        PayoutButton.RECORD_SENT -> sending = p
                        PayoutButton.NOT_ARRIVED -> failing = p
                        PayoutButton.DECIDE -> deciding = p
                    }
                }
            )
        }
    }

    confirming?.let { (payout, action) ->
        AlertDialog(
            onDismissRequest = { confirming = null },
            title = { Text(action.label) },
            text = { Text(action.confirm.orEmpty()) },
            confirmButton = {
                TextButton(onClick = { confirming = null; viewModel.runAction(payout, action) }) { Text("تأكيد") }
            },
            dismissButton = { TextButton(onClick = { confirming = null }) { Text("إلغاء") } }
        )
    }
    sending?.let { p ->
        ReferenceFeeDialog(
            title = "سجّل التحويل",
            subtitle = "${p.wage.display.toArabicNumerals()} إلى ${p.payeeWallet.toLocalPhone()} (${p.payeeProviderName})",
            feeNote = ReserveAdminTexts.text("payout_fee_note"),
            onDismiss = { sending = null }
        ) { reference, fee, _ -> viewModel.markSent(p, reference, fee) }
    }
    failing?.let { p ->
        NotesDialog(
            title = "التحويل لم يصل",
            message = "يبقى التحويل الفاشل في السجل، ويعود الأجر إلى قائمة التحويل برقم جديد.",
            subtitle = "${p.worker.name} · ${p.wage.display.toArabicNumerals()}",
            onDismiss = { failing = null }
        ) { _, reason -> viewModel.markFailed(p, reason) }
    }
    deciding?.let { p ->
        NotesDialog(
            title = "قرار بعد الاعتراض",
            message = "يُدفع: يعود إلى قائمة التحويل. لا يُدفع: تعود حصة المنشأة إلى رصيدها، والدعم إلى البرنامج.",
            subtitle = "${p.business.name} · ${formatArabicDate(p.workDate)}",
            choices = listOf("pay" to "يُدفع", "release" to "لا يُدفع"),
            onDismiss = { deciding = null }
        ) { choice, note -> viewModel.decide(p, choice, note) }
    }
}

@Composable
private fun PayoutCard(
    p: ReservePayout,
    onCopied: (String) -> Unit,
    onAction: (ServerAction) -> Unit,
    onButton: (PayoutButton) -> Unit,
) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.Top) {
                Text(p.worker.name.ifBlank { "—" }, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Medium)
                val color = when {
                    p.overdue -> MaterialTheme.colorScheme.error
                    p.status == "QUEUED" -> MaterialTheme.colorScheme.primary
                    else -> MaterialTheme.colorScheme.secondary
                }
                AdminBadge(p.statusDisplay, color)
            }
            Muted("${p.business.name} · ${formatArabicDate(p.workDate)} · ${p.programme.name}")
            CopyRow("الأجر كاملًا", p.wage.display.toArabicNumerals(), ReserveFormat.plain(p.wage.amount), onCopied)
            CopyRow("محفظة العامل في ${p.payeeProviderName}", p.payeeWallet.toLocalPhone(), p.payeeWallet.toLocalPhone(), onCopied)
            Muted(ReserveAdmin.sharesLine(p))
            ReserveAdmin.dueLine(p)?.let {
                Muted(it, bold = p.overdue, color = if (p.overdue) MaterialTheme.colorScheme.error else null)
            }
            ReserveAdmin.waitingLine(p)?.let {
                Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.secondary)
            }
            p.transfers.forEach { Muted(ReserveAdmin.transferLine(it)) }
            ReserveAdmin.providerActions(p).forEach { action ->
                Button(onClick = { onAction(action) }, modifier = Modifier.fillMaxWidth()) { Text(action.label) }
            }
            when (val button = ReserveAdmin.button(p)) {
                PayoutButton.NOT_ARRIVED ->
                    OutlinedButton(onClick = { onButton(button) }, modifier = Modifier.fillMaxWidth()) { Text(button.label) }
                null -> {}
                else -> Button(onClick = { onButton(button) }, modifier = Modifier.fillMaxWidth()) { Text(button.label) }
            }
        }
    }
}
