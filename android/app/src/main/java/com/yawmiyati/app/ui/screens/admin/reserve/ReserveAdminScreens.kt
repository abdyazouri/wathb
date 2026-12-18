package com.yawmiyati.app.ui.screens.admin.reserve

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.CallMade
import androidx.compose.material.icons.automirrored.filled.CallReceived
import androidx.compose.material.icons.automirrored.filled.Undo
import androidx.compose.material.icons.filled.Balance
import androidx.compose.material.icons.filled.CalendarMonth
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.ReserveAdmin
import com.yawmiyati.app.data.admin.ReserveAdminTexts
import com.yawmiyati.app.data.admin.ReserveSection
import com.yawmiyati.app.data.api.ReserveRefundResponse
import com.yawmiyati.app.data.programmes.ReserveFormat
import com.yawmiyati.app.ui.screens.admin.AdminBackBar
import com.yawmiyati.app.ui.screens.admin.AdminBadge
import com.yawmiyati.app.ui.screens.admin.AdminToolRow
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.utils.toArabicNumerals
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.ReserveCountViewModel
import com.yawmiyati.app.viewmodels.ReserveRefundsViewModel
import com.yawmiyati.app.viewmodels.ReserveWeeksViewModel

/**
 * «الرصيد المحجوز» (admin): the wages to send from the merchant wallet, the businesses' transfers in, the refunds, the
 * weeks and their seats, and the count of every account that holds Wathb money.
 */
@Composable
fun ReserveHubScreen(onBack: () -> Unit, onOpen: (ReserveSection) -> Unit) {
    LaunchedEffect(Unit) { ReserveAdminTexts.load() }  // the fee and deadline sentences of the screens below
    Scaffold(topBar = { AdminBackBar("الرصيد المحجوز", onBack) }) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            item { Spacer(Modifier.height(6.dp)) }
            items(ReserveSection.entries, key = { it.name }) { section ->
                AdminToolRow(section.title, section.subtitle, section.icon()) { onOpen(section) }
            }
        }
    }
}

private fun ReserveSection.icon(): ImageVector = when (this) {
    ReserveSection.PAYOUTS -> Icons.AutoMirrored.Filled.CallMade
    ReserveSection.TOPUPS -> Icons.AutoMirrored.Filled.CallReceived
    ReserveSection.REFUNDS -> Icons.AutoMirrored.Filled.Undo
    ReserveSection.WEEKS -> Icons.Filled.CalendarMonth
    ReserveSection.COUNT -> Icons.Filled.Balance
}

/** The screen of one row of «الرصيد المحجوز». */
@Composable
fun ReserveSectionScreen(section: ReserveSection, onBack: () -> Unit) = when (section) {
    ReserveSection.PAYOUTS -> ReservePayoutsScreen(onBack)
    ReserveSection.TOPUPS -> ReserveTopUpsScreen(onBack)
    ReserveSection.REFUNDS -> ReserveRefundsScreen(onBack)
    ReserveSection.WEEKS -> ReserveWeeksScreen(onBack)
    ReserveSection.COUNT -> ReserveCountScreen(onBack)
}

// ── «الإعادات» ────────────────────────────────────────────────────────────────

@Composable
fun ReserveRefundsScreen(onBack: () -> Unit, viewModel: ReserveRefundsViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var sending by remember { mutableStateOf<ReserveRefundResponse?>(null) }
    var cancelling by remember { mutableStateOf<ReserveRefundResponse?>(null) }

    ReserveScaffold(
        title = ReserveSection.REFUNDS.title, onBack = onBack, state = state, snackbar = snackbar,
        message = message, onMessageShown = viewModel::messageShown, onRefresh = viewModel::load
    ) { rows ->
        if (rows.isEmpty()) item { EmptyLine("لا إعادات مستحقة.") }
        items(rows, key = { it.id }) { r ->
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(r.business?.name ?: "—", Modifier.weight(1f), style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Medium)
                        Text(r.amount.display.toArabicNumerals(), style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
                    }
                    Muted("${r.programme?.name.orEmpty()} · ${ReserveAdmin.refundReason(r.reason)}")
                    Text(
                        if (r.destinationWallet.isEmpty()) "لا محفظة معروفة: اكتبها عند التسجيل."
                        else "إلى ${r.destinationWallet.toLocalPhone()} (${ReserveAdmin.paymentMethod(r.destinationProvider)})",
                        style = MaterialTheme.typography.bodyMedium
                    )
                    Muted((if (r.overdue) "فات موعدها: " else "قبل ") + ReserveFormat.moment(r.dueBy),
                        color = if (r.overdue) MaterialTheme.colorScheme.error else null)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = { sending = r }, modifier = Modifier.weight(1f)) { Text("أُعيد: سجّل الرقم") }
                        OutlinedButton(onClick = { cancelling = r }, modifier = Modifier.weight(1f)) { Text("إلغاء") }
                    }
                }
            }
        }
    }

    sending?.let { r ->
        ReferenceFeeDialog(
            title = "سجّل الإعادة",
            subtitle = "${r.amount.display.toArabicNumerals()} إلى ${r.business?.name.orEmpty()}",
            feeNote = ReserveAdminTexts.text("refund_fee_note"),
            askDestination = r.destinationWallet.isEmpty(),
            onDismiss = { sending = null }
        ) { reference, fee, destination -> viewModel.markSent(r, reference, fee, destination) }
    }
    cancelling?.let { r ->
        NotesDialog(
            title = "إلغاء الإعادة",
            message = "مثلًا: عادت المنشأة إلى البرنامج قبل الإرسال.",
            subtitle = "${r.business?.name.orEmpty()} · ${r.amount.display.toArabicNumerals()}",
            onDismiss = { cancelling = null }
        ) { _, reason -> viewModel.cancel(r, reason) }
    }
}

// ── «الأسابيع والمقاعد» ───────────────────────────────────────────────────────

@Composable
fun ReserveWeeksScreen(onBack: () -> Unit, viewModel: ReserveWeeksViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }

    ReserveScaffold(
        title = ReserveSection.WEEKS.title, onBack = onBack, state = state, snackbar = snackbar,
        message = message, onMessageShown = viewModel::messageShown, onRefresh = viewModel::load
    ) { rows ->
        if (rows.isEmpty()) item { EmptyLine("لا أسابيع بعد.") }
        items(rows, key = { it.id }) { w ->
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(w.programme.name, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Medium)
                        AdminBadge(
                            w.statusDisplay,
                            if (w.status == "RUNNING") MaterialTheme.colorScheme.tertiary
                            else MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                    Muted(ReserveAdmin.weekDaysLine(w))
                    Muted("موعد التحويل ${ReserveFormat.moment(w.deadline)} · البديل حتى ${ReserveFormat.moment(w.replacementDeadline)}")
                    Text(
                        "الدعم: صُرف ${w.supportUsed.display.toArabicNumerals()} من ${w.supportReserved.display.toArabicNumerals()}",
                        style = MaterialTheme.typography.bodyMedium
                    )
                    w.seats.forEach { s -> Text(ReserveAdmin.seatLine(s), style = MaterialTheme.typography.bodyMedium) }
                }
            }
        }
    }
}

// ── «مطابقة الحسابات» ─────────────────────────────────────────────────────────

@Composable
fun ReserveCountScreen(onBack: () -> Unit, viewModel: ReserveCountViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val busy by viewModel.busy.collectAsState()
    val saveError by viewModel.saveError.collectAsState()
    val saved by viewModel.saved.collectAsState()
    val rules by ReserveAdminTexts.rules.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    val balances = remember { mutableStateMapOf<Int, String>() }
    var note by remember { mutableStateOf("") }
    var addingAccount by remember { mutableStateOf(false) }
    var funding by remember { mutableStateOf(false) }

    LaunchedEffect(saved) { if (saved > 0) { balances.clear(); note = "" } }

    ReserveScaffold(
        title = ReserveSection.COUNT.title, onBack = onBack, state = state, snackbar = snackbar,
        message = message, onMessageShown = viewModel::messageShown, onRefresh = viewModel::load
    ) { data ->
        val reconcileNote = rules?.texts?.get("reconcile_note").orEmpty()
        items(ReserveAdmin.dueNotes(data.due, reconcileNote)) { (text, isError) ->
            NoteBox(text, if (isError) MaterialTheme.colorScheme.errorContainer else WathbGoldLight)
        }
        item { SectionHeading("ما يحفظه وَثْب حسب التطبيق") }
        item {
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    ReserveAdmin.visibleParts(data).forEach { (label, value) -> DetailLine(label, value) }
                    data.holding("total")?.let { DetailLine("المجموع", it.display.toArabicNumerals()) }
                }
            }
        }
        item { SectionHeading("رصيد كل حساب الآن") }
        if (data.accounts.isEmpty()) item { NoteBox("أضف الحسابات التي تحفظ مال وَثْب أولًا.", WathbGoldLight) }
        items(data.accounts, key = { "account-${it.id}" }) { a ->
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                ShekelField(ReserveAdmin.accountLabel(a), balances[a.id].orEmpty()) { balances[a.id] = it }
                a.lastBalance?.let { last ->
                    Muted("آخر عدّ: ${last.display.toArabicNumerals()} في ${ReserveFormat.moment(a.lastAsOf)}")
                }
            }
        }
        if (data.accounts.isNotEmpty()) {
            item {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = note, onValueChange = { note = it }, label = { Text("ملاحظة (اختيارية)") },
                        modifier = Modifier.fillMaxWidth()
                    )
                    saveError?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error) }
                    Button(
                        onClick = { viewModel.save(data.accounts, balances.toMap(), note) },
                        enabled = !busy && ReserveAdmin.countBalances(data.accounts, balances.toMap()) != null,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                        else Text("حفظ العدّ")
                    }
                }
            }
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { addingAccount = true }, modifier = Modifier.weight(1f)) { Text("حساب جديد") }
                OutlinedButton(onClick = { funding = true }, modifier = Modifier.weight(1f)) { Text("تمويل تشغيلي") }
            }
        }
        if (data.counts.isNotEmpty()) {
            item { SectionHeading("آخر العدّات") }
            items(data.counts, key = { "count-${it.id}" }) { c ->
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(ReserveFormat.moment(c.asOf), Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge,
                                fontWeight = FontWeight.Medium)
                            AdminBadge(
                                ReserveAdmin.countBadge(c),
                                if (c.matches) MaterialTheme.colorScheme.tertiary else MaterialTheme.colorScheme.error
                            )
                        }
                        Muted("الحسابات ${c.snapshotTotal.display.toArabicNumerals()} · التطبيق ${c.appTotal.display.toArabicNumerals()}")
                    }
                }
            }
        }
    }

    if (addingAccount) {
        NotesDialog(
            title = "حساب جديد",
            message = "اكتب اسم الحساب كما يظهر في كشفه (دون رقمه كاملًا).",
            choices = ReserveAdmin.ACCOUNT_KINDS,
            onDismiss = { addingAccount = false }
        ) { kind, name -> viewModel.addAccount(kind, name) }
    }
    if (funding) {
        ReferenceFeeDialog(
            title = "تمويل تشغيلي",
            subtitle = "مال وَثْب الذي يغطي رسوم التحويلات.",
            feeLabel = "المبلغ",
            onDismiss = { funding = false }
        ) { reference, amount, _ -> viewModel.fund(reference, amount) }
    }
}
