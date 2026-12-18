package com.yawmiyati.app.ui.screens.admin.reserve

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SelectableDates
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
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
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.ReserveAdmin
import com.yawmiyati.app.data.admin.ReserveAdminTexts
import com.yawmiyati.app.data.admin.ReserveSection
import com.yawmiyati.app.data.api.NamedRef
import com.yawmiyati.app.data.api.ReserveClaim
import com.yawmiyati.app.data.api.ReserveTopUp
import com.yawmiyati.app.data.api.ReserveTopUpRequest
import com.yawmiyati.app.data.programmes.ReserveFormat
import com.yawmiyati.app.ui.components.ArabicDigitsPicker
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicNumerals
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.ReserveTopUpsViewModel
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZoneOffset

/** What the top-up form starts with: empty, or a «أعلمنا بتحويلك» to match. */
private data class TopUpDraft(
    val business: Int? = null,
    val programme: Int? = null,
    val amount: Long = 0,
    val reference: String = "",
    val wallet: String = "",
    val claim: ReserveClaim? = null,
)

/**
 * «تحويلات المنشآت»: record what reached the merchant wallet, match a business's «أعلمنا بتحويلك» (or say it did not
 * arrive), and void a transfer recorded by mistake.
 */
@Composable
fun ReserveTopUpsScreen(onBack: () -> Unit, viewModel: ReserveTopUpsViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val pairs by viewModel.pairs.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var recording by remember { mutableStateOf<TopUpDraft?>(null) }
    var rejecting by remember { mutableStateOf<ReserveClaim?>(null) }
    var voiding by remember { mutableStateOf<ReserveTopUp?>(null) }

    ReserveScaffold(
        title = ReserveSection.TOPUPS.title,
        onBack = onBack,
        state = state,
        snackbar = snackbar,
        message = message,
        onMessageShown = viewModel::messageShown,
        onRefresh = viewModel::load,
        actions = {
            TextButton(onClick = { recording = TopUpDraft() }) {
                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                Text("تسجيل وارد")
            }
        }
    ) { data ->
        if (data.claims.isNotEmpty()) {
            item { SectionHeading("«أعلمنا بتحويلك» (${data.claims.size.toArabic()})") }
            items(data.claims, key = { "claim-${it.id}" }) { c ->
                ClaimCard(
                    c,
                    onMatch = {
                        recording = TopUpDraft(c.business.id, c.programme.id, c.amount.amount, c.reference, c.sourceWallet, c)
                    },
                    onReject = { rejecting = c }
                )
            }
        }
        item { SectionHeading("آخر التحويلات المسجّلة") }
        if (data.topups.isEmpty()) item { EmptyLine("لا تحويلات بعد.") }
        items(data.topups, key = { "topup-${it.id}" }) { t -> TopUpCard(t, onVoid = { voiding = t }) }
    }

    recording?.let { draft ->
        TopUpDialog(draft, pairs, onDismiss = { recording = null }) { viewModel.record(it) }
    }
    rejecting?.let { c ->
        NotesDialog(
            title = "رفض الإعلام",
            message = "لم يصل هذا التحويل إلى المحفظة التجارية.",
            subtitle = "${c.business.name} · ${c.amount.display.toArabicNumerals()}",
            onDismiss = { rejecting = null }
        ) { _, note -> viewModel.reject(c, note) }
    }
    voiding?.let { t ->
        NotesDialog(
            title = "إلغاء تحويل مسجّل خطأ",
            message = "لا يُلغى إن صُرف منه شيء.",
            subtitle = "${t.business.name} · ${t.amountCredited.display.toArabicNumerals()} · ${t.reference}",
            onDismiss = { voiding = null }
        ) { _, reason -> viewModel.void(t, reason) }
    }
}

@Composable
private fun ClaimCard(c: ReserveClaim, onMatch: () -> Unit, onReject: () -> Unit) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(c.business.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
            Muted("${c.programme.name} · ${formatArabicDate(c.createdAt)}")
            Text(
                "${c.amount.display.toArabicNumerals()} · الرقم ${c.reference} · من ${c.sourceWallet.toLocalPhone()}",
                style = MaterialTheme.typography.bodyMedium
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = onMatch, modifier = Modifier.weight(1f)) { Text("طابِق وسجّل") }
                OutlinedButton(onClick = onReject, modifier = Modifier.weight(1f)) { Text("لم يصل") }
            }
        }
    }
}

@Composable
private fun TopUpCard(t: ReserveTopUp, onVoid: () -> Unit) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(t.business.name, Modifier.weight(1f), style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Medium)
                Text(
                    t.amountCredited.display.toArabicNumerals(), style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                    color = if (t.voided) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.primary,
                    textDecoration = if (t.voided) TextDecoration.LineThrough else null
                )
            }
            Muted("${t.programme.name} · ${formatArabicDate(t.receivedOn)} · ${t.reference}")
            if (t.fee.amount > 0) {
                Muted("أُرسل ${t.amountSent.display.toArabicNumerals()}، والرسوم ${t.fee.display.toArabicNumerals()}")
            }
            if (t.voided) Muted("ملغى: ${t.voidReason}", color = MaterialTheme.colorScheme.error)
            else TextButton(onClick = onVoid) { Text("إلغاء", color = MaterialTheme.colorScheme.error) }
        }
    }
}

/** «تسجيل وارد»: the business and programme, the amount sent and the fee, the day it arrived, the number and wallet. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun TopUpDialog(
    draft: TopUpDraft,
    pairs: List<Pair<NamedRef, NamedRef>>,
    onDismiss: () -> Unit,
    onSave: suspend (ReserveTopUpRequest) -> String?,
) {
    val gaza = remember { ZoneId.of("Asia/Gaza") }
    val today = remember { LocalDate.now(gaza) }
    var pair by remember { mutableStateOf(if (draft.business != null && draft.programme != null) "${draft.business}-${draft.programme}" else "") }
    var sent by remember { mutableStateOf(if (draft.amount > 0) ReserveFormat.plain(draft.amount) else "") }
    var fee by remember { mutableStateOf("") }
    var date by remember { mutableStateOf(today) }
    var reference by remember { mutableStateOf(draft.reference) }
    var wallet by remember { mutableStateOf(draft.wallet) }
    var provider by remember { mutableStateOf("JAWWAL_PAY") }
    var picking by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    val options = buildList {
        addAll(pairs.map { (b, p) -> "${b.id}-${p.id}" to "${b.name} · ${p.name}" })
        // A claim's pair is always offered, even before its week shows in the list.
        draft.claim?.let { c ->
            val key = "${c.business.id}-${c.programme.id}"
            if (none { it.first == key }) add(key to "${c.business.name} · ${c.programme.name}")
        }
    }
    val amount = ReserveAdmin.agorot(sent)
    val canSave = !busy && pair.isNotEmpty() && (amount ?: 0) > 0 && reference.isNotBlank() && wallet.isNotBlank()

    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text("تسجيل وارد") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                MenuField("المنشأة والبرنامج", pair, options, { pair = it }, enabled = draft.claim == null)
                ShekelField("المبلغ المُرسَل", sent) { sent = it }
                ShekelField("رسوم التحويل (إن وُجدت)", fee) { fee = it }
                Muted(ReserveAdminTexts.text("topup_fee_note"))
                OutlinedButton(onClick = { picking = true }, modifier = Modifier.fillMaxWidth()) {
                    Text("تاريخ الوصول: ${formatArabicDate(date.toString())}")
                }
                OutlinedTextField(
                    value = reference, onValueChange = { reference = it }, label = { Text("رقم التحويل") },
                    singleLine = true, textStyle = latinFieldTextStyle(), modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(
                    value = wallet, onValueChange = { wallet = it }, label = { Text("المحفظة التي حُوِّل منها") },
                    singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                    modifier = Modifier.fillMaxWidth()
                )
                MenuField("جهتها", provider, ReserveAdmin.PROVIDERS, { provider = it })
                error?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = {
            TextButton(
                enabled = canSave,
                onClick = {
                    val ids = pair.split("-").mapNotNull { it.toIntOrNull() }
                    if (ids.size != 2 || amount == null) return@TextButton
                    val feeAgorot = ReserveAdmin.fee(fee)
                    if (feeAgorot == null) { error = ReserveAdmin.FEE_FORMAT_ERROR; return@TextButton }
                    busy = true
                    scope.launch {
                        val failure = onSave(
                            ReserveTopUpRequest(
                                business = ids[0], programme = ids[1], amountSent = amount, fee = feeAgorot,
                                receivedOn = date.toString(), reference = reference.trim(),
                                sourceWallet = ReserveAdmin.wallet(wallet), sourceProvider = provider,
                                claim = draft.claim?.id
                            )
                        )
                        busy = false
                        if (failure == null) onDismiss() else error = failure
                    }
                }
            ) { if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("تسجيل") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("إلغاء") } }
    )

    if (picking) {
        // The calendar's days are UTC midnights; no day after today (Gaza).
        val state = rememberDatePickerState(
            initialSelectedDateMillis = date.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli(),
            selectableDates = object : SelectableDates {
                override fun isSelectableDate(utcTimeMillis: Long) =
                    !Instant.ofEpochMilli(utcTimeMillis).atZone(ZoneOffset.UTC).toLocalDate().isAfter(today)
                override fun isSelectableYear(year: Int) = year <= today.year
            }
        )
        DatePickerDialog(
            onDismissRequest = { picking = false },
            confirmButton = {
                TextButton(onClick = {
                    state.selectedDateMillis?.let {
                        date = Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate()
                    }
                    picking = false
                }) { Text("تأكيد") }
            },
            dismissButton = { TextButton(onClick = { picking = false }) { Text("إلغاء") } }
        ) {
            ArabicDigitsPicker { DatePicker(state = state, showModeToggle = false) }
        }
    }
}
