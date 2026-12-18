package com.yawmiyati.app.ui.screens.admin.programmes

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.EventAvailable
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.admin.Shekels
import com.yawmiyati.app.data.admin.WathbMoneyAction
import com.yawmiyati.app.data.admin.WathbMoneyRules
import com.yawmiyati.app.data.api.MoneyEntryRequest
import com.yawmiyati.app.data.api.ProgrammeInfo
import com.yawmiyati.app.data.api.WathbMoney
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.reserve.DetailLine
import com.yawmiyati.app.ui.screens.admin.reserve.MenuField
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.NotesDialog
import com.yawmiyati.app.ui.screens.admin.reserve.SectionHeading
import com.yawmiyati.app.ui.screens.admin.reserve.ShekelField
import com.yawmiyati.app.ui.screens.admin.reserve.WakingLoading
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicNumerals
import com.yawmiyati.app.viewmodels.Loadable
import com.yawmiyati.app.viewmodels.MoneyDialog
import com.yawmiyati.app.viewmodels.ProgrammeDetailViewModel
import kotlinx.coroutines.launch

/**
 * «رصيد البرنامج» on a «وَثْب يدفع عنكم» programme (admin): what the institution transferred, what Wathb paid the
 * businesses, what went back, and the actions: a transfer in, a return, keeping the rest for the next programme,
 * carrying it there, cancelling before the start, voiding a mistake.
 */
internal fun LazyListScope.wathbMoneySection(p: ProgrammeInfo, viewModel: ProgrammeDetailViewModel, onOpenDaily: () -> Unit) {
    item(key = "money") { WathbMoneySection(p, viewModel, onOpenDaily) }
}

@Composable
private fun WathbMoneySection(p: ProgrammeInfo, viewModel: ProgrammeDetailViewModel, onOpenDaily: () -> Unit) {
    val state by viewModel.money.collectAsState()
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        SectionHeading("رصيد البرنامج")
        when (val s = state) {
            Loadable.Loading -> Column(Modifier.heightIn(max = 160.dp)) { WakingLoading() }
            is Loadable.Failed -> Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
                Text(s.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                TextButton(onClick = viewModel::retryMoney) { Text("إعادة المحاولة") }
            }
            is Loadable.Ready -> MoneyContent(p, s.data, onOpenDaily) { viewModel.openMoneyDialog(it) }
        }
    }
}

@Composable
private fun MoneyContent(p: ProgrammeInfo, data: WathbMoney, onOpenDaily: () -> Unit, open: (MoneyDialog) -> Unit) {
    val b = data.balance
    WathbMoneyRules.notice(data)?.let {
        NoteBox(it, if (b.overdue) MaterialTheme.colorScheme.errorContainer else WathbGoldLight)
    }
    WathbMoneyRules.notFundedNote(data)?.let { NoteBox(it, WathbGoldLight) }
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            WathbMoneyRules.numbers(b).forEach { (label, value) -> DetailLine(label, value) }
        }
    }
    Column {
        WathbMoneyRules.actions(p, b).forEach { action ->
            TextButton(onClick = {
                open(
                    when (action) {
                        WathbMoneyAction.INCOMING -> MoneyDialog.Entry(incoming = true)
                        WathbMoneyAction.RETURN -> MoneyDialog.Entry(incoming = false)
                        WathbMoneyAction.CARRY -> MoneyDialog.Carry
                        WathbMoneyAction.KEEP -> MoneyDialog.Keep
                        WathbMoneyAction.CANCEL -> MoneyDialog.Cancel
                    }
                )
            }) {
                Text(action.label, color = if (action == WathbMoneyAction.CANCEL) MaterialTheme.colorScheme.error
                                          else MaterialTheme.colorScheme.primary)
            }
        }
    }
    TextButton(onClick = onOpenDaily) {
        Icon(Icons.Filled.EventAvailable, contentDescription = null, modifier = Modifier.padding(end = 6.dp))
        Text("الدفع اليومي لهذا البرنامج", fontWeight = FontWeight.Medium)
    }
    if (data.entries.isNotEmpty()) {
        Text("القيود", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
        data.entries.forEach { e -> EntryCard(e) { open(MoneyDialog.Void(e)) } }
    }
    if (data.payments.isNotEmpty()) {
        Text("دفعات وَثْب للمنشآت", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
        data.payments.forEach { pay ->
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text("${pay.business.name} · ${formatArabicDate(pay.workDate)}", style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.Medium)
                    Muted(WathbMoneyRules.paymentLine(pay))
                }
            }
        }
    }
    Muted(b.feeLine)
}

@Composable
private fun EntryCard(e: WathbMoney.Entry, onVoid: () -> Unit) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(e.kindDisplay, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
                Text(
                    e.amount.display.toArabicNumerals(), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold,
                    color = if (e.voided) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.primary,
                    textDecoration = if (e.voided) TextDecoration.LineThrough else null
                )
            }
            Muted(WathbMoneyRules.entryLine(e))
            if (e.voided) Muted("أُلغي: ${e.voidReason}", color = MaterialTheme.colorScheme.error)
            else TextButton(onClick = onVoid) { Text("إلغاء القيد") }
        }
    }
}

/** The dialog open on «رصيد البرنامج» (kept at the screen level so it outlives the list's scrolling). */
@Composable
internal fun WathbMoneyDialogs(p: ProgrammeInfo?, viewModel: ProgrammeDetailViewModel) {
    val dialog by viewModel.moneyDialog.collectAsState()
    val money by viewModel.money.collectAsState()
    if (p == null) return
    val balance = (money as? Loadable.Ready)?.data?.balance
    val close = { viewModel.openMoneyDialog(null) }
    when (val d = dialog) {
        null -> {}
        is MoneyDialog.Entry -> MoneyEntryDialog(
            title = WathbMoneyRules.entryTitle(d.incoming),
            suggested = if (d.incoming) null else balance?.returnable?.amount,
            onDismiss = close
        ) { viewModel.recordEntry(d.incoming, it) }
        MoneyDialog.Keep -> NotesDialog(
            title = "إبقاء المتبقي للبرنامج القادم",
            message = "بطلب كتابي من المؤسسة. يبقى المتبقي محجوزًا حتى تنقله إلى برنامجها القادم أو تعيده.",
            onDismiss = close
        ) { _, note -> viewModel.keepForNext(note) }
        MoneyDialog.Carry -> CarryDialog(amount = balance?.returnable?.amount ?: 0, viewModel = viewModel, onDismiss = close)
        MoneyDialog.Cancel -> NotesDialog(
            title = "إلغاء البرنامج قبل بدايته",
            message = AppRules.text("wathb_cancel_admin", WathbMoneyRules.CANCEL_TEXT),
            onDismiss = close
        ) { _, note -> viewModel.cancel(note) }
        is MoneyDialog.Void -> NotesDialog(
            title = "إلغاء قيد خاطئ",
            message = "لا يُحذف القيد، بل يُلغى ولا يُحسب، وتصل المؤسسة رسالة تصحيح.",
            subtitle = "${d.entry.kindDisplay}: ${d.entry.amount.display.toArabicNumerals()}",
            onDismiss = close
        ) { _, reason -> viewModel.voidEntry(d.entry, reason) }
    }
}

/** A transfer in or a return: amount in shekels, date, the transfer reference, a note. */
@Composable
private fun MoneyEntryDialog(
    title: String,
    suggested: Long?,
    onDismiss: () -> Unit,
    onSave: suspend (MoneyEntryRequest) -> String?,
) {
    val today = remember { gazaToday() }
    var shekels by remember { mutableStateOf(suggested?.let { Shekels.text(it) }.orEmpty()) }
    var date by remember { mutableStateOf(today) }
    var reference by remember { mutableStateOf("") }
    var note by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text(title) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                ShekelField("المبلغ", shekels) { shekels = it }
                DateField("التاريخ", date, { date = it }, max = today)
                OutlinedTextField(value = reference, onValueChange = { reference = it }, label = { Text("رقم التحويل") },
                    singleLine = true, textStyle = latinFieldTextStyle(), modifier = Modifier.fillMaxWidth())
                OutlinedTextField(value = note, onValueChange = { note = it }, label = { Text("ملاحظة (اختيارية)") },
                    modifier = Modifier.fillMaxWidth())
                FieldError(error)
            }
        },
        confirmButton = {
            TextButton(
                enabled = !busy && WathbMoneyRules.canSaveEntry(shekels, reference),
                onClick = {
                    val agorot = Shekels.agorot(shekels) ?: return@TextButton
                    busy = true
                    error = null
                    scope.launch {
                        val failure = onSave(
                            MoneyEntryRequest(agorot, date.toString(), reference.trim(), note.trim().ifEmpty { null })
                        )
                        busy = false
                        if (failure == null) onDismiss() else error = failure
                    }
                }
            ) { if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("حفظ") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("إلغاء") } }
    )
}

/** The rest moves to the institution's next «وَثْب يدفع عنكم» programme. */
@Composable
private fun CarryDialog(amount: Long, viewModel: ProgrammeDetailViewModel, onDismiss: () -> Unit) {
    var targets by remember { mutableStateOf<List<ProgrammeInfo>?>(null) }
    var target by remember { mutableStateOf("") }
    var shekels by remember { mutableStateOf(Shekels.text(amount)) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) { targets = viewModel.carryTargets() }
    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text("نقل إلى البرنامج القادم") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                val list = targets
                when {
                    list == null -> CircularProgressIndicator(Modifier.size(24.dp))
                    list.isEmpty() -> NoteBox(WathbMoneyRules.CARRY_EMPTY, WathbGoldLight)
                    else -> MenuField("البرنامج القادم", target, list.map { it.id.toString() to it.name }, { target = it },
                        placeholder = "اختر")
                }
                ShekelField("المبلغ", shekels) { shekels = it }
                Muted("يُحسب في تمويل البرنامج القادم.")
                FieldError(error)
            }
        },
        confirmButton = {
            TextButton(
                enabled = !busy && target.toIntOrNull() != null && (Shekels.agorot(shekels) ?: 0) > 0,
                onClick = {
                    val to = target.toIntOrNull() ?: return@TextButton
                    val agorot = Shekels.agorot(shekels) ?: return@TextButton
                    busy = true
                    error = null
                    scope.launch {
                        val failure = viewModel.carry(to, agorot)
                        busy = false
                        if (failure == null) onDismiss() else error = failure
                    }
                }
            ) { if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("نقل") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("إلغاء") } }
    )
}

/**
 * The demo service only (app/config demo_mode): walk this «وَثْب يدفع عنكم» programme's reserve cycle in one sitting
 * (backend reserve/demo.py). Each press moves the programme's clock to the next point and runs the real cycle there.
 * Audited. Shown only by ProgrammeDetailRules.showsDemoClock, and the server routes it only on the demo service.
 */
@Composable
internal fun DemoReserveClockSection(viewModel: ProgrammeDetailViewModel) {
    val state by viewModel.demo.collectAsState()
    val busy by viewModel.busy.collectAsState()
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionHeading("دورة الرصيد المحجوز (عرض)")
        when (val s = state) {
            null, Loadable.Loading -> Column(Modifier.heightIn(max = 160.dp)) { WakingLoading() }
            is Loadable.Failed -> Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
                Text(s.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                TextButton(onClick = viewModel::retryDemo) { Text("إعادة المحاولة") }
            }
            is Loadable.Ready -> {
                val clock = s.data
                Text("وقت العرض: ${clock.nowDisplay}", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
                clock.week?.let { week ->
                    Text("أسبوع ${formatArabicDate(week.firstDay)} – ${formatArabicDate(week.lastDay)}: ${week.statusDisplay}",
                        style = MaterialTheme.typography.bodyMedium)
                    (week.seats + week.payouts).forEach { Muted("• $it") }
                    if (week.refundsDue > 0) Muted("• إعادات مستحقة: ${week.refundsDue.toArabic()}")
                }
                val next = clock.next
                if (next != null) {
                    Button(
                        onClick = viewModel::moveDemoClock, enabled = !busy, modifier = Modifier.fillMaxWidth(),
                        colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.secondary)
                    ) {
                        if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp,
                            color = MaterialTheme.colorScheme.onSecondary)
                        else Text("انتقل إلى: ${next.label}")
                    }
                    Muted("يصير وقت العرض ${next.atDisplay}، وتجري الدورة الحقيقية عنده.")
                } else {
                    NoteBox("انتهت أسابيع البرنامج.", WathbGoldLight)
                }
            }
        }
        Muted("على الخادم التجريبي فقط، وكل نقلة مسجّلة في سجل التدقيق.")
    }
}
