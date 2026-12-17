package com.yawmiyati.app.ui.screens.business

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.api.ReserveAccountResponse
import com.yawmiyati.app.data.api.ReserveSeatResponse
import com.yawmiyati.app.data.api.ReserveSummaryResponse
import com.yawmiyati.app.data.api.ReserveTransferNotice
import com.yawmiyati.app.data.programmes.ReserveFormat
import com.yawmiyati.app.ui.components.EmptyState
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.ui.components.PullableState
import com.yawmiyati.app.ui.components.Refreshable
import com.yawmiyati.app.ui.utils.digitsOnly
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicNumerals
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.ReserveUiState
import com.yawmiyati.app.viewmodels.ReserveViewModel

/**
 * «حسابي ← الرصيد المحجوز»: in the weeks where Wathb pays the workers' wages, the business transfers its share to
 * Wathb's merchant wallet before the deadline; Wathb pays each worker the full wage from it. What is left is netted in
 * the next request, or goes back to the wallet the business paid from.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ReserveBalanceScreen(onBack: () -> Unit, viewModel: ReserveViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val busy by viewModel.busy.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    val context = LocalContext.current
    var notifying by remember { mutableStateOf<ReserveAccountResponse?>(null) }
    var refunding by remember { mutableStateOf<ReserveAccountResponse?>(null) }

    LaunchedEffect(message) {
        message?.let { snackbar.showSnackbar(it); viewModel.messageShown() }
    }

    val copy: (String, String) -> Unit = { label, value ->
        (context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager)
            .setPrimaryClip(ClipData.newPlainText(label, value))
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("الرصيد المحجوز") },
                navigationIcon = {
                    IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع") }
                }
            )
        },
        snackbarHost = { SnackbarHost(snackbar) }
    ) { padding ->
        Refreshable(isRefreshing = false, onRefresh = { viewModel.load() }, modifier = Modifier.padding(padding)) {
            when (val s = state) {
                is ReserveUiState.Loading -> PullableState { LoadingIndicator() }
                is ReserveUiState.Error -> PullableState { ErrorMessage(message = s.message, onRetry = { viewModel.load() }) }
                is ReserveUiState.Success -> if (s.summary.accounts.isEmpty()) {
                    PullableState {
                        EmptyState(
                            message = s.summary.text("empty"),
                            modifier = Modifier.fillMaxSize()
                        )
                    }
                } else LazyColumn(
                    modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    item { Spacer(Modifier.height(8.dp)) }
                    s.summary.text("intro").takeIf { it.isNotBlank() }?.let { intro ->
                        item { Text(intro, style = MaterialTheme.typography.bodyMedium) }
                    }
                    items(s.summary.accounts, key = { it.id }) { account ->
                        AccountCard(s.summary, account, copy, onNotify = { notifying = account },
                            onRefund = { refunding = account })
                    }
                    item { Spacer(Modifier.height(16.dp)) }
                }
            }
        }
    }

    notifying?.let { account ->
        TransferNoticeDialog(
            account = account,
            walletNote = (state as? ReserveUiState.Success)?.summary?.text("notice_wallet_note").orEmpty(),
            busy = busy,
            onDismiss = { notifying = null },
            onSend = { notice -> viewModel.notifyTransfer(notice) { notifying = null } },
        )
    }
    refunding?.let { account ->
        AlertDialog(
            onDismissRequest = { refunding = null },
            title = { Text("إعادة الرصيد") },
            text = { Text(account.refundConfirm.orEmpty().toArabicNumerals()) },
            confirmButton = {
                TextButton(enabled = !busy, onClick = { viewModel.requestRefund(account.programme.id); refunding = null }) {
                    Text("نعم، أعيدوه")
                }
            },
            dismissButton = { TextButton(onClick = { refunding = null }) { Text("إلغاء") } }
        )
    }
}

@Composable
private fun AccountCard(
    summary: ReserveSummaryResponse,
    a: ReserveAccountResponse,
    copy: (String, String) -> Unit,
    onNotify: () -> Unit,
    onRefund: () -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(a.programme.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Line("متاح", a.free.display)
                Line("محجوز لأسبوع جارٍ", a.committed.display)
                if (a.held.amount > 0) Line("معلّق لأجور لم تُحوَّل بعد", a.held.display)
                Line("المجموع", a.total.display)
            }
        }
        val open = ReserveFormat.openSeat(a)
        if (open != null) RequestCard(summary, a, open, copy, onNotify)
        a.seats.filter { it.status != "INVITED" }.forEach { SeatCard(it) }
        val refund = ReserveFormat.dueRefund(a)
        if (refund != null) {
            Text(
                "إعادة ${refund.amount.display.toArabicNumerals()} إلى المحفظة ${refund.destinationWallet.toLocalPhone()} قبل ${ReserveFormat.moment(refund.dueBy)}.",
                style = MaterialTheme.typography.bodyMedium
            )
        } else if (a.free.amount > 0 && open == null) {
            OutlinedButton(onClick = onRefund, modifier = Modifier.fillMaxWidth()) { Text("أعيدوا رصيدي المتاح") }
        }
        if (a.entries.isNotEmpty()) {
            Text("آخر الحركات", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
            a.entries.forEach { e ->
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(e.kindDisplay, style = MaterialTheme.typography.bodyMedium)
                        Text(formatArabicDate(e.at.take(10)), style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Text(e.amount.display.toArabicNumerals(), style = MaterialTheme.typography.bodyMedium)
                }
            }
        }
    }
}

@Composable
private fun RequestCard(
    summary: ReserveSummaryResponse,
    a: ReserveAccountResponse,
    seat: ReserveSeatResponse,
    copy: (String, String) -> Unit,
    onNotify: () -> Unit,
) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("مطلوب لأسبوع ${formatArabicDate(seat.firstDay)} – ${formatArabicDate(seat.lastDay)}",
                style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
            Line("حصتكم من أجور الأسبوع", seat.share.display)
            Line("المتاح في رصيدكم يُخصم منها", a.free.display)
            CopyLine("حوّلوا", seat.requested.display.toArabicNumerals(), ReserveFormat.plain(seat.requested.amount), copy)
            if (summary.merchant.wallet.isNotBlank()) {
                CopyLine("إلى محفظة وَثْب", summary.merchant.wallet.toLocalPhone(), summary.merchant.wallet.toLocalPhone(), copy)
            }
            Text(
                "قبل ${ReserveFormat.moment(seat.deadline)}. ${summary.text("request_note")}",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Button(onClick = onNotify, modifier = Modifier.fillMaxWidth()) { Text("حوّلت: أعلمني وَثْب") }
        }
    }
}

@Composable
private fun SeatCard(seat: ReserveSeatResponse) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(Modifier.fillMaxWidth()) {
                Text("أسبوع ${formatArabicDate(seat.firstDay)}", Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
                Text(seat.statusDisplay, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
            }
            Text(
                "الحصة ${seat.share.display.toArabicNumerals()} · صُرف منها ${seat.used.display.toArabicNumerals()} · حتى ${seat.capacity.toArabic()} عمال يوميًا",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            if (seat.replacement) {
                Text("بديلًا عن منشأة أخرى، لهذا الأسبوع فقط.", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

@Composable
private fun Line(label: String, value: String) {
    Row(Modifier.fillMaxWidth()) {
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value.toArabicNumerals(), style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
private fun CopyLine(label: String, shown: String, copied: String, copy: (String, String) -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(label, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(shown, style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
        }
        IconButton(onClick = { copy(label, copied) }) { Icon(Icons.Filled.ContentCopy, contentDescription = "نسخ $label") }
    }
}

/** «أعلمنا بتحويلك»: the amount, the transfer number and the wallet it came from. */
@Composable
private fun TransferNoticeDialog(
    account: ReserveAccountResponse,
    walletNote: String,
    busy: Boolean,
    onDismiss: () -> Unit,
    onSend: (ReserveTransferNotice) -> Unit,
) {
    val suggested = ReserveFormat.openSeat(account)?.let(ReserveFormat::stillToPay) ?: 0
    var amount by remember { mutableStateOf(if (suggested > 0) ReserveFormat.plain(suggested) else "") }
    var reference by remember { mutableStateOf("") }
    var wallet by remember { mutableStateOf("") }
    val agorot = ReserveFormat.agorot(amount)
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("أعلمنا بتحويلك") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(value = amount, onValueChange = { amount = it }, label = { Text("المبلغ المحوَّل (₪)") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), singleLine = true)
                OutlinedTextField(value = reference, onValueChange = { reference = it }, label = { Text("رقم العملية") },
                    singleLine = true)
                OutlinedTextField(value = wallet, onValueChange = { wallet = it }, label = { Text("المحفظة التي حوّلتم منها") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone), singleLine = true)
                if (walletNote.isNotBlank()) Text(walletNote, style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = {
            TextButton(
                enabled = !busy && agorot != null && agorot > 0 && reference.isNotBlank() && wallet.digitsOnly().isNotEmpty(),
                onClick = {
                    onSend(ReserveTransferNotice(account.programme.id, agorot ?: 0, reference.trim(), wallet.digitsOnly()))
                }
            ) { Text("إرسال") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("إلغاء") } }
    )
}
