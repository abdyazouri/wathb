package com.yawmiyati.app.ui.screens.admin.reserve

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.PayoutButton
import com.yawmiyati.app.data.admin.PayoutGroup
import com.yawmiyati.app.data.admin.ReserveAdmin
import com.yawmiyati.app.data.admin.ReserveAdminTexts
import com.yawmiyati.app.data.admin.ReserveSection
import com.yawmiyati.app.data.api.ReservePayout
import com.yawmiyati.app.data.api.ServerAction
import com.yawmiyati.app.data.payments.ServerLinks
import com.yawmiyati.app.data.programmes.ReserveFormat
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.components.openServerLink
import com.yawmiyati.app.ui.screens.admin.AdminBadge
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabicNumerals
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.Loadable
import com.yawmiyati.app.viewmodels.ReservePayoutsViewModel
import kotlinx.coroutines.launch

/**
 * «الأجور المستحقة»: the wages to send in full from the merchant wallet (manual mode), each with its number recorded;
 * a transfer that did not arrive; the decision on a day held by a dispute; and the provider buttons the server offers
 * (one payout, or all at once), each after the server's confirmation. By business, each with its workers' days. Where
 * the server sends Jawwal Pay's transfer code, a row's button opens the dialer with it, and a business's workers can be
 * paid one after another (one USSD call each); the admin then records each, since the app cannot see the outcome.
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
    /** One business's workers paid one after another: the payouts, the business, where we are (-1: closed). Kept
     *  while the dialer is open, so the next one is waiting on return. */
    var queue by rememberSaveable { mutableStateOf<List<Int>>(emptyList()) }
    var queueBusiness by rememberSaveable { mutableStateOf("") }
    var queueAt by rememberSaveable { mutableIntStateOf(-1) }
    val loaded = (state as? Loadable.Ready)?.data.orEmpty()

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
        ReserveAdmin.groups(rows).forEach { group ->
            item(key = "business-${group.business.id}") {
                val dialable = ReserveAdmin.dialQueue(group)
                BusinessHeader(group, dialable.size) {
                    queue = dialable
                    queueBusiness = group.business.name
                    queueAt = ReserveAdmin.nextInQueue(dialable, 0, rows)
                }
            }
            items(group.rows, key = { it.id }) { p ->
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
    }

    if (queueAt >= 0) {
        PayoutQueueDialog(
            business = queueBusiness,
            position = queueAt,
            count = queue.size,
            payout = queue.getOrNull(queueAt)?.let { id -> loaded.firstOrNull { it.id == id } },
            onCopied = copied,
            onMark = { p, reference ->
                viewModel.markSentByCode(p, reference).also { failure ->
                    if (failure == null) queueAt = ReserveAdmin.nextInQueue(queue, queueAt + 1, viewModel.rows())
                }
            },
            onSkip = { queueAt = ReserveAdmin.nextInQueue(queue, queueAt + 1, loaded) },
            onClose = { queueAt = -1 }
        )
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
        // Sent through Jawwal Pay's transfer code: the number from its message is optional, and no fee is asked.
        val byCode = ReserveAdmin.dialAction(p) != null
        ReferenceFeeDialog(
            title = "سجّل التحويل",
            subtitle = "${p.wage.display.toArabicNumerals()} إلى ${p.payeeWallet.toLocalPhone()} (${p.payeeProviderName})",
            feeNote = ReserveAdminTexts.text("payout_fee_note"),
            byCode = byCode,
            onDismiss = { sending = null }
        ) { reference, fee, _ ->
            if (byCode) viewModel.markSentByCode(p, reference) else viewModel.markSent(p, reference, fee)
        }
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
            ReserveAdmin.dialAction(p)?.let { DialBlock(it, onCopied) }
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

/** A business on «الأجور المستحقة», and the way through its workers one after another when the server sends codes. */
@Composable
private fun BusinessHeader(group: PayoutGroup, dialable: Int, onQueue: () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(group.business.name, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
        Muted(ReserveAdmin.workersLine(group))
        if (dialable > 0) {
            Button(onClick = onQueue, modifier = Modifier.fillMaxWidth()) { Text(ReserveAdmin.queueButton(dialable)) }
        }
    }
}

/** Jawwal Pay's transfer code for one payout: the button opens the dialer with it; on the demo, the code as text and
 *  why nothing dials (the server sends no url there). */
@Composable
private fun DialBlock(action: ServerAction, onCopied: (String) -> Unit) {
    val context = LocalContext.current
    val code = action.code ?: return
    val target = ServerLinks.target(action.url)
    if (target != null) {
        CopyRow("رمز التحويل", ServerLinks.ltr(code), code, onCopied)
        Button(onClick = { openServerLink(context, target) }, modifier = Modifier.fillMaxWidth()) { Text(action.label) }
    } else {
        Column {
            Muted("رمز التحويل")
            Text(ServerLinks.ltr(code), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
        }
        action.note?.takeIf { it.isNotBlank() }?.let { Muted(it, color = MaterialTheme.colorScheme.error) }
    }
}

/**
 * One business's workers, one after another: the code of the current one, the dialer, then «حُوّل: سجّل والتالي» (the
 * number from Jawwal Pay's message optional) or «تخطَّ». Each transfer is its own USSD call; after the dialer the
 * dialog is still here with the same worker, to record, and then the next one.
 */
@Composable
private fun PayoutQueueDialog(
    business: String,
    position: Int,
    count: Int,
    payout: ReservePayout?,
    onCopied: (String) -> Unit,
    onMark: suspend (ReservePayout, String) -> String?,
    onSkip: () -> Unit,
    onClose: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val action = payout?.let(ReserveAdmin::dialAction)
    key(payout?.id) {
        var reference by remember { mutableStateOf("") }
        var busy by remember { mutableStateOf(false) }
        var error by remember { mutableStateOf<String?>(null) }
        AlertDialog(
            onDismissRequest = { if (!busy) onClose() },
            title = { Text(business) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (payout == null || action == null) {
                        Text(ReserveAdmin.QUEUE_DONE, style = MaterialTheme.typography.bodyLarge)
                    } else {
                        Muted(ReserveAdmin.queueProgress(position, count))
                        Text(payout.worker.name.ifBlank { "—" }, style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold)
                        Muted("${formatArabicDate(payout.workDate)} · ${payout.wage.display.toArabicNumerals()}")
                        DialBlock(action, onCopied)
                        OutlinedTextField(
                            value = reference, onValueChange = { reference = it.take(100) },
                            label = { Text(ReserveAdmin.USSD_REFERENCE_LABEL) }, singleLine = true,
                            textStyle = latinFieldTextStyle(), modifier = Modifier.fillMaxWidth()
                        )
                        Muted(ReserveAdmin.USSD_MARK_NOTE)
                        error?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error) }
                    }
                }
            },
            confirmButton = {
                if (payout == null || action == null) TextButton(onClick = onClose) { Text("إغلاق") }
                else TextButton(enabled = !busy, onClick = {
                    busy = true
                    scope.launch {
                        val failure = onMark(payout, reference.trim())
                        busy = false
                        error = failure
                    }
                }) {
                    if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                    else Text("حُوّل: سجّل والتالي")
                }
            },
            dismissButton = {
                if (payout != null && action != null) {
                    Row {
                        TextButton(enabled = !busy, onClick = onClose) { Text("إغلاق") }
                        TextButton(enabled = !busy, onClick = onSkip) { Text("تخطَّ") }
                    }
                }
            }
        )
    }
}
