package com.yawmiyati.app.ui.screens.admin.fund

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SnackbarHostState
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
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.AdminFundRepository
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.DirectDonationRules
import com.yawmiyati.app.data.admin.DonationRules
import com.yawmiyati.app.data.admin.FundLabels
import com.yawmiyati.app.data.admin.NewCampaignRules
import com.yawmiyati.app.data.admin.ProgrammeFlags
import com.yawmiyati.app.data.admin.ProgrammeLabels
import com.yawmiyati.app.data.admin.SimulateDonationRules
import com.yawmiyati.app.data.api.FundCampaign
import com.yawmiyati.app.data.api.FundCategoryOption
import com.yawmiyati.app.data.api.FundDonation
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.programmes.DateField
import com.yawmiyati.app.ui.screens.admin.programmes.FieldError
import com.yawmiyati.app.ui.screens.admin.programmes.gazaToday
import com.yawmiyati.app.ui.screens.admin.reserve.DetailLine
import com.yawmiyati.app.ui.screens.admin.reserve.EmptyLine
import com.yawmiyati.app.ui.screens.admin.reserve.MenuField
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.screens.admin.reserve.ShekelField
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.viewmodels.FundCampaignsViewModel
import com.yawmiyati.app.viewmodels.FundDonationsViewModel
import kotlinx.coroutines.launch

// ── «الحملات» ──

@Composable
internal fun CampaignsScreen(onBack: () -> Unit, onOpen: (FundRoute) -> Unit, viewModel: FundCampaignsViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    ReserveScaffold(
        title = "الحملات", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
        actions = {
            TextButton(onClick = { onOpen(FundRoute.NewCampaign()) }) {
                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                Text("حملة جديدة")
            }
        }
    ) { list ->
        if (list.isEmpty()) item { EmptyLine("لا حملات بعد.") }
        items(list, key = { "campaign-${it.id}" }) { c -> CampaignCard(c) { viewModel.setStatus(c, it) } }
    }
}

@Composable
private fun CampaignCard(c: FundCampaign, onStatus: (String) -> Unit) {
    var menu by remember { mutableStateOf(false) }
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.Top) {
                Text(c.titleAr, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
                Box {
                    TextButton(onClick = { menu = true }) { ToneBadge(c.statusDisplay, FundLabels.campaignStatus(c.status)) }
                    DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                        FundLabels.statuses.forEach { (value, label) ->
                            DropdownMenuItem(text = { Text(label) }, enabled = value != c.status,
                                onClick = { menu = false; onStatus(value) })
                        }
                    }
                }
            }
            Muted(c.titleEn)
            Muted(FundLabels.campaignLine(c))
        }
    }
}

@Composable
internal fun NewCampaignScreen(nonce: Long, onBack: () -> Unit, onDone: (String) -> Unit) {
    val repository = remember(nonce) { AdminFundRepository() }
    var titleAr by remember(nonce) { mutableStateOf("") }
    var titleEn by remember(nonce) { mutableStateOf("") }
    var kind by remember(nonce) { mutableStateOf("PILOT") }
    var currency by remember(nonce) { mutableStateOf("USD") }
    var target by remember(nonce) { mutableStateOf("") }
    var url by remember(nonce) { mutableStateOf("") }
    var busy by remember(nonce) { mutableStateOf(false) }
    var error by remember(nonce) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    fun create() {
        val request = NewCampaignRules.request(titleAr, titleEn, kind, currency, target, url)
            ?: run { error = NewCampaignRules.TARGET_ERROR; return }
        busy = true
        scope.launch {
            when (val r = repository.createCampaign(request)) {
                is AdminResult.Success -> onDone("أُنشئت الحملة")
                is AdminResult.Error -> error = r.message
            }
            busy = false
        }
    }

    FundFormScreen("حملة جديدة", onBack, busy) {
        OutlinedTextField(titleAr, { titleAr = it }, label = { Text("العنوان بالعربية") }, singleLine = true,
            modifier = Modifier.fillMaxWidth())
        OutlinedTextField(titleEn, { titleEn = it }, label = { Text("العنوان بالإنجليزية") }, singleLine = true,
            textStyle = latinFieldTextStyle(), modifier = Modifier.fillMaxWidth())
        Text("النوع", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        ChoiceChips(FundLabels.kinds, kind) { kind = it }
        MenuField("العملة", currency, FundLabels.currencies.map { it to it }, { currency = it })
        OutlinedTextField(target, { target = it }, label = { Text("الهدف المعروض ($currency)") }, singleLine = true,
            placeholder = { Text("٠") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
            modifier = Modifier.fillMaxWidth())
        OutlinedTextField(url, { url = it }, label = { Text("رابط Chuffed (اختياري)") }, singleLine = true,
            textStyle = latinFieldTextStyle(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
            modifier = Modifier.fillMaxWidth())
        FieldError(error)
        FundButton("إنشاء الحملة", loading = busy, enabled = NewCampaignRules.canCreate(titleAr, titleEn), onClick = ::create)
    }
}

// ── «التبرعات» ──

@Composable
internal fun DonationsScreen(onBack: () -> Unit, onOpen: (FundRoute) -> Unit, viewModel: FundDonationsViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val filter by viewModel.filter.collectAsState()
    val demoMode by ProgrammeFlags.demoMode.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    ReserveScaffold(
        title = "التبرعات", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
        actions = {
            IconButton(onClick = { onOpen(FundRoute.DirectDonation()) }) {
                Icon(Icons.Filled.Add, contentDescription = "تسجيل تبرع مباشر")
            }
            if (demoMode) {
                IconButton(onClick = { onOpen(FundRoute.SimulateDonation()) }) {
                    Icon(Icons.Filled.AutoAwesome, contentDescription = "محاكاة تبرع")
                }
            }
        },
        header = { item { ChoiceChips(FundLabels.donationFilters, filter, viewModel::setFilter) } }
    ) { list ->
        if (list.isEmpty()) item { EmptyLine("لا تبرعات هنا.") }
        items(list, key = { "donation-${it.id}" }) { d -> DonationRow(d) { onOpen(FundRoute.Donation(d)) } }
    }
}

@Composable
private fun DonationRow(d: FundDonation, onClick: () -> Unit) {
    val (label, tone) = FundLabels.donationBadge(d)
    Card(onClick = onClick, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(FundLabels.donorName(d), Modifier.weight(1f), style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Medium)
                if (d.isDirect) ToneBadge("مباشر", com.yawmiyati.app.data.admin.FundTone.TERTIARY)
                ToneBadge(label, tone)
            }
            Text(d.amount.display + (d.ilsReceived?.let { " ← ${it.display}" } ?: ""), style = MaterialTheme.typography.bodyMedium)
            Muted(FundLabels.categoryLine(d))
            Muted(formatArabicDate(d.donatedAt))
        }
    }
}

/** A donation: its details, its category (until it enters its pool), «رقم مرجعي جديد» and, for a direct one, the reversal. */
@Composable
internal fun DonationScreen(donation: FundDonation, onBack: () -> Unit, onDone: (String) -> Unit) {
    val repository = remember(donation) { AdminFundRepository() }
    var category by remember(donation) { mutableStateOf(donation.category) }
    var busy by remember(donation) { mutableStateOf(false) }
    var confirmRenew by remember(donation) { mutableStateOf(false) }
    var reversing by remember(donation) { mutableStateOf(false) }
    var reason by remember(donation) { mutableStateOf("") }
    var error by remember(donation) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    fun run(call: suspend () -> AdminResult<FundDonation>, done: String) {
        busy = true
        scope.launch {
            when (val r = call()) {
                is AdminResult.Success -> onDone(done)
                is AdminResult.Error -> error = r.message
            }
            busy = false
        }
    }

    fun reverse() {
        if (reason.isBlank()) { error = DonationRules.REASON_ERROR; return }
        run({ repository.reverseDonation(donation.id, reason.trim()) }, "أُلغي بقيد عكسي")
    }

    FundFormScreen("تبرع", onBack, busy) {
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            DonationRules.details(donation).forEach { (label, value) -> DetailLine(label, value) }
        }
        DonationRules.reversedNote(donation)?.let { NoteBox(it, MaterialTheme.colorScheme.errorContainer) }
        HorizontalDivider()
        MenuField("الفئة", category, ProgrammeLabels.categories, { category = it },
            enabled = !DonationRules.categoryLocked(donation), placeholder = "بلا فئة")
        if (!donation.isReversed) {
            if (DonationRules.inPool(donation)) Muted(DonationRules.IN_POOL_NOTE)
            else FundButton("حفظ الفئة", loading = busy, enabled = DonationRules.canSaveCategory(donation, category)) {
                run({ repository.setDonationCategory(donation.id, category) }, "حُفظت الفئة")
            }
        }
        if (DonationRules.showsNewReference(donation)) {
            OutlinedButton(onClick = { confirmRenew = true }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                Text("رقم مرجعي جديد")
            }
            Muted(DonationRules.NEW_REFERENCE_NOTE)
        }
        if (DonationRules.showsReverse(donation)) {
            TextButton(onClick = { reversing = true }, enabled = !busy) {
                Text("إلغاء بقيد عكسي", color = MaterialTheme.colorScheme.error, fontWeight = FontWeight.Medium)
            }
            Muted(DonationRules.REVERSE_NOTE)
        } else if (DonationRules.showsUsedNote(donation)) {
            Muted(DonationRules.USED_NOTE)
        }
        FieldError(error)
    }

    if (confirmRenew) {
        AlertDialog(
            onDismissRequest = { confirmRenew = false },
            title = { Text("رقم مرجعي جديد؟") },
            text = { Text("يصل المتبرّع رقمٌ جديد، والرقم السابق يتوقف.") },
            confirmButton = {
                TextButton(onClick = {
                    confirmRenew = false
                    run({ repository.newDonationReference(donation.id) }, "أُرسل رقم جديد إلى «البريد الصادر»")
                }) { Text("إصدار") }
            },
            dismissButton = { TextButton(onClick = { confirmRenew = false }) { Text("تراجع") } }
        )
    }
    if (reversing) {
        AlertDialog(
            onDismissRequest = { reversing = false },
            title = { Text("إلغاء بقيد عكسي") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("يبقى التبرع في السجل، ويُعكس ما دخل الوعاء، ويتوقف رقمه المرجعي.")
                    OutlinedTextField(reason, { reason = it }, label = { Text("السبب") }, modifier = Modifier.fillMaxWidth())
                }
            },
            confirmButton = {
                TextButton(onClick = { reversing = false; reverse() }) {
                    Text("إلغاء التبرع", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = { TextButton(onClick = { reversing = false }) { Text("تراجع") } }
        )
    }
}

/**
 * «تسجيل تبرع مباشر»: money that reached the fund's wallet without Chuffed. Received at once; the donor gets the usual
 * thank-you email with a reference code.
 */
@Composable
internal fun DirectDonationScreen(nonce: Long, onBack: () -> Unit, onDone: (String) -> Unit) {
    val repository = remember(nonce) { AdminFundRepository() }
    var shekels by remember(nonce) { mutableStateOf("") }
    var date by remember(nonce) { mutableStateOf(gazaToday()) }
    var email by remember(nonce) { mutableStateOf("") }
    var name by remember(nonce) { mutableStateOf("") }
    var category by remember(nonce) { mutableStateOf("") }
    var reference by remember(nonce) { mutableStateOf("") }
    var withOriginal by remember(nonce) { mutableStateOf(false) }
    var original by remember(nonce) { mutableStateOf("") }
    var currency by remember(nonce) { mutableStateOf("USD") }
    var fee by remember(nonce) { mutableStateOf("") }
    var categories by remember(nonce) { mutableStateOf<List<FundCategoryOption>?>(null) }
    var busy by remember(nonce) { mutableStateOf(false) }
    var error by remember(nonce) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(nonce) {
        categories = when (val r = repository.directDonationOptions()) {
            is AdminResult.Success -> r.data.categories
            is AdminResult.Error -> { error = r.message; emptyList() }
        }
    }

    fun record() {
        val feeAgorot = DirectDonationRules.fee(fee) ?: run { error = DirectDonationRules.FEE_ERROR; return }
        val request = DirectDonationRules.request(shekels, date, email, name, category, reference, withOriginal, original,
            currency, feeAgorot) ?: return
        busy = true
        error = null
        scope.launch {
            when (val r = repository.recordDirectDonation(request)) {
                is AdminResult.Success -> onDone(DirectDonationRules.doneMessage(r.data))
                is AdminResult.Error -> error = r.message
            }
            busy = false
        }
    }

    FundFormScreen("تسجيل تبرع مباشر", onBack, busy) {
        Text(DirectDonationRules.INTRO, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        ShekelField("المبلغ الواصل إلى المحفظة", shekels) { shekels = it }
        DateField("تاريخ الوصول", date, { date = it }, max = gazaToday())
        OutlinedTextField(reference, { reference = it }, label = { Text("رقم التحويل إلى المحفظة") }, singleLine = true,
            textStyle = latinFieldTextStyle(), modifier = Modifier.fillMaxWidth())
        OutlinedTextField(email, { email = it }, label = { Text("بريد المتبرّع") }, singleLine = true,
            textStyle = latinFieldTextStyle(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email),
            modifier = Modifier.fillMaxWidth())
        OutlinedTextField(name, { name = it }, label = { Text("الاسم الأول (اختياري)") }, singleLine = true,
            modifier = Modifier.fillMaxWidth())
        categories?.let { list ->
            MenuField("الفئة (اختياري)", category, listOf("" to "يختارها المتبرّع") + list.map { it.value to it.label },
                { category = it })
            if (list.isEmpty()) Muted(DirectDonationRules.NO_PROGRAMMES)
        }
        SwitchRow("المبلغ الأصلي بعملة أخرى", withOriginal) { withOriginal = it }
        if (withOriginal) {
            MenuField("العملة", currency, DirectDonationRules.originalCurrencies.map { it to it }, { currency = it })
            OutlinedTextField(original, { original = it }, label = { Text("المبلغ الأصلي ($currency)") }, singleLine = true,
                placeholder = { Text("٠") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                modifier = Modifier.fillMaxWidth())
        }
        ShekelField("رسوم وَثْب (اختياري، لا رسوم إن تُركت)", fee) { fee = it }
        FieldError(error)
        FundButton("تسجيل التبرع", loading = busy,
            enabled = DirectDonationRules.ready(shekels, email, reference, withOriginal, original), onClick = ::record)
    }
}

/** The demo service only: a donation signed and posted through the real webhook handler. */
@Composable
internal fun SimulateDonationScreen(nonce: Long, onBack: () -> Unit, onDone: (String) -> Unit) {
    val repository = remember(nonce) { AdminFundRepository() }
    var email by remember(nonce) { mutableStateOf("donor@example.com") }
    var name by remember(nonce) { mutableStateOf("") }
    var amount by remember(nonce) { mutableStateOf("25") }
    var currency by remember(nonce) { mutableStateOf("USD") }
    var category by remember(nonce) { mutableStateOf("") }
    var busy by remember(nonce) { mutableStateOf(false) }
    var error by remember(nonce) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    fun send() {
        val request = SimulateDonationRules.request(email, name, amount, currency, category) ?: return
        busy = true
        scope.launch {
            when (val r = repository.simulateDonation(request)) {
                is AdminResult.Success -> onDone(SimulateDonationRules.doneMessage(r.data))
                is AdminResult.Error -> error = r.message
            }
            busy = false
        }
    }

    FundFormScreen("محاكاة تبرع", onBack, busy) {
        NoteBox(SimulateDonationRules.NOTE, WathbGoldLight)
        OutlinedTextField(email, { email = it }, label = { Text("البريد") }, singleLine = true,
            textStyle = latinFieldTextStyle(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email),
            modifier = Modifier.fillMaxWidth())
        OutlinedTextField(name, { name = it }, label = { Text("الاسم الأول") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        MenuField("العملة", currency, FundLabels.currencies.map { it to it }, { currency = it })
        OutlinedTextField(amount, { amount = it }, label = { Text("المبلغ ($currency)") }, singleLine = true,
            placeholder = { Text("٠") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
            modifier = Modifier.fillMaxWidth())
        MenuField("الفئة", category, listOf("" to "بلا فئة") + ProgrammeLabels.categories, { category = it })
        FieldError(error)
        FundButton("محاكاة التبرع", loading = busy, enabled = SimulateDonationRules.canSend(email, amount), onClick = ::send)
    }
}
