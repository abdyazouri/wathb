package com.yawmiyati.app.ui.screens.admin.programmes

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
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
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.AdminProgrammesRepository
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.FundProgrammeRules
import com.yawmiyati.app.data.admin.ProgrammeDetailRules
import com.yawmiyati.app.data.admin.ProgrammeEdit
import com.yawmiyati.app.data.admin.ProgrammeFlags
import com.yawmiyati.app.data.admin.ProgrammeLabels
import com.yawmiyati.app.data.admin.Shekels
import com.yawmiyati.app.data.api.ProgrammeInfo
import com.yawmiyati.app.data.api.ProgrammeMembership
import com.yawmiyati.app.data.api.ProgrammeSummary
import com.yawmiyati.app.data.api.SuggestedBusiness
import com.yawmiyati.app.ui.screens.admin.AdminBackBar
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.fund.FundRoute
import com.yawmiyati.app.ui.screens.admin.fund.fundProgrammeSection
import com.yawmiyati.app.ui.screens.admin.reserve.DetailLine
import com.yawmiyati.app.ui.screens.admin.reserve.EmptyLine
import com.yawmiyati.app.ui.screens.admin.reserve.MenuField
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.NotesDialog
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.screens.admin.reserve.SectionHeading
import com.yawmiyati.app.ui.screens.admin.reserve.ShekelField
import com.yawmiyati.app.ui.screens.admin.reserve.WakingLoading
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toShekels
import com.yawmiyati.app.ui.utils.toArabicNumerals
import com.yawmiyati.app.viewmodels.Loadable
import com.yawmiyati.app.viewmodels.ProgrammeDetailViewModel
import kotlinx.coroutines.launch
import java.time.LocalDate

/**
 * A programme: details (with «تعديل»), on a fund programme «صندوق وَثْب» (its quorum and weeks), on a «وَثْب يدفع عنكم»
 * programme its balance (with «الدفع اليومي لهذا البرنامج»), participating businesses (add from
 * the suggestions, «إنهاء المشاركة», the wallet consent), the summary numbers (the /org/ dashboard's) and, on the demo
 * service, «محاكاة أسبوع (عرض)».
 */
@Composable
internal fun ProgrammeDetailScreen(id: Int, name: String, onBack: () -> Unit, onOpen: (ProgrammesRoute) -> Unit) {
    val viewModel: ProgrammeDetailViewModel = viewModel(key = "programme-$id") { ProgrammeDetailViewModel(id) }
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val busy by viewModel.busy.collectAsState()
    val demoMode by ProgrammeFlags.demoMode.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var ending by remember { mutableStateOf<ProgrammeMembership?>(null) }
    var consenting by remember { mutableStateOf<Pair<ProgrammeMembership, Boolean>?>(null) }
    var cancelling by remember { mutableStateOf(false) }
    val loaded = (state as? Loadable.Ready)?.data

    ReserveScaffold(
        title = loaded?.programme?.name ?: name, onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::refresh,
        actions = {
            loaded?.takeIf { ProgrammeDetailRules.canChange(it.programme) }?.let {
                TextButton(onClick = { onOpen(ProgrammesRoute.EditProgramme(it.programme)) }) { Text("تعديل") }
            }
        }
    ) { data ->
        val p = data.programme
        item { Header(p) }
        item { Details(p) }
        if (ProgrammeDetailRules.showsCancel(p)) {
            item {
                TextButton(onClick = { cancelling = true }) {
                    Text(ProgrammeDetailRules.CANCEL_TITLE, color = MaterialTheme.colorScheme.error, fontWeight = FontWeight.Medium)
                }
            }
        }
        if (FundProgrammeRules.showsSection(p.fundingPath)) {
            fundProgrammeSection(viewModel) { week -> onOpen(ProgrammesRoute.Fund(FundRoute.Week(week))) }
        }
        if (ProgrammeDetailRules.showsMoney(p)) {
            wathbMoneySection(p, viewModel) { onOpen(ProgrammesRoute.Fund(FundRoute.Daily(p.id))) }
            if (ProgrammeDetailRules.showsDemoClock(p, demoMode)) item { DemoReserveClockSection(viewModel) }
        }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Row(Modifier.weight(1f)) { SectionHeading("المنشآت") }
                if (ProgrammeDetailRules.canChange(p)) {
                    TextButton(onClick = { onOpen(ProgrammesRoute.AddBusinesses(p.id, p.operatingDaysPerWeek)) }) {
                        Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                        Text("إضافة")
                    }
                }
            }
        }
        val list = p.businesses.orEmpty()
        if (list.isEmpty()) item { NoteBox("لا منشآت في البرنامج بعد.", WathbGoldLight) }
        items(list, key = { "membership-${it.id}" }) { m ->
            MembershipCard(p, m, onEnd = { ending = m }, onConsent = { withdraw -> consenting = m to withdraw })
        }
        item { SectionHeading("الملخّص") }
        item { SummaryGrid(data.summary) }
        if (ProgrammeDetailRules.showsSimulate(demoMode)) {
            item {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Button(
                        onClick = viewModel::simulateWeek, enabled = !busy, modifier = Modifier.fillMaxWidth(),
                        colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.secondary)
                    ) {
                        if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp,
                            color = MaterialTheme.colorScheme.onSecondary)
                        else Text("محاكاة أسبوع (عرض)")
                    }
                    Muted("على الخادم التجريبي فقط: أسبوع من الأيام المُقرّة للمنشآت التجريبية، ضمن سقف كل منشأة.")
                }
            }
        }
    }

    WathbMoneyDialogs(loaded?.programme, viewModel)
    if (cancelling) loaded?.programme?.let { p ->
        NotesDialog(
            title = ProgrammeDetailRules.CANCEL_TITLE,
            message = ProgrammeDetailRules.cancelMessage(p),
            onDismiss = { cancelling = false }
        ) { _, note -> viewModel.cancelBeforeStart(note) }
    }
    consenting?.let { (m, withdraw) ->
        NotesDialog(
            title = ProgrammeDetailRules.consentTitle(withdraw),
            message = ProgrammeDetailRules.consentMessage(m, withdraw),
            subtitle = m.name,
            onDismiss = { consenting = null }
        ) { _, note -> viewModel.consent(m, withdraw, note) }
    }
    ending?.let { m ->
        AlertDialog(
            onDismissRequest = { ending = null },
            title = { Text("إنهاء المشاركة") },
            text = { Text("تنتهي مشاركة «${m.name}» اليوم. فرص العمل بعد اليوم التي لم يُقبل فيها عامل تخرج من البرنامج.") },
            confirmButton = {
                TextButton(onClick = { ending = null; viewModel.endParticipation(m) }) {
                    Text("إنهاء المشاركة اليوم", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = { TextButton(onClick = { ending = null }) { Text("تراجع") } }
        )
    }
}

@Composable
private fun Header(p: ProgrammeInfo) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(p.institution.name, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            StageBadge(p.stage)
        }
        Text(programmeSpan(p), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun Details(p: ProgrammeInfo) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            DetailLine("مسار التمويل", ProgrammeLabels.fundingPath(p.fundingPath))
            if (p.fundingPath != "FUND") p.payerDisplay?.let { DetailLine("من يدفع للمنشآت", it) }
            p.cancelledOn?.let { DetailLine("أُلغي", formatArabicDate(it)) }
            DetailLine("الأجر المرجعي", p.referenceDailyWage.display.toArabicNumerals())
            DetailLine("حصة الدعم لليوم", p.supportPerDay.display.toArabicNumerals())
            DetailLine("أيام التشغيل", "${p.operatingDaysPerWeek.toArabic()} في الأسبوع")
            DetailLine("الميزانية", p.supportBudget.display.toArabicNumerals())
            DetailLine("الأهلية", p.eligibilityDisplay)
            DetailLine("طريقة دفع الحصة", p.sharePaymentMethod)
        }
    }
}

@Composable
private fun MembershipCard(p: ProgrammeInfo, m: ProgrammeMembership, onEnd: () -> Unit, onConsent: (withdraw: Boolean) -> Unit) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(m.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
            Muted(ProgrammeDetailRules.capLine(m))
            if (m.leftOn != null) {
                Muted("انتهت مشاركتها في ${formatArabicDate(m.leftOn)}")
            } else if (ProgrammeDetailRules.canEnd(p, m)) {
                TextButton(onClick = onEnd) { Text("إنهاء المشاركة", color = MaterialTheme.colorScheme.error) }
            }
            if (ProgrammeDetailRules.showsConsent(p)) {
                val line = ProgrammeDetailRules.consentLine(m)
                if (line != null) {
                    Muted(line)
                    TextButton(onClick = { onConsent(true) }) { Text("سحب الموافقة") }
                } else {
                    TextButton(onClick = { onConsent(false) }) { Text("تسجيل موافقتها على مشاركة المحفظة") }
                }
            }
        }
    }
}

@Composable
private fun SummaryGrid(s: ProgrammeSummary) {
    val p = s.placements
    val dayCards = if (p != null) listOf(
        // a placement programme: the portal dashboard's definitions, each day counted once
        Triple("الأيام الموثّقة", p.verified.toArabic(), "بإثبات آخر ${p.otherProof.toArabic()}"),
        Triple("الأيام المسجَّلة", p.recorded.toArabic(),
            "لم يُدفع أجرها بعد ${p.unpaid.toArabic()} · بانتظار الإقرار ${p.awaiting.toArabic()} · اعتراض مفتوح ${p.disputed.toArabic()}"),
        Triple("أيام خارج المسجَّلة", p.outside.toArabic(),
            "غياب ${p.absent.toArabic()} · بعذر ${p.excused.toArabic()} · لم تُسجَّل بعد ${p.open.toArabic()}"),
    ) else listOf(
        Triple("الأيام الموثّقة", s.days.verified.toArabic(), null),
        Triple("بإثبات آخر", s.days.otherProof.toArabic(), null),
        Triple("قيد الانتظار", s.days.pending.toArabic(),
            "بانتظار الإقرار ${s.days.awaitingAck.toArabic()} · اعتراض مفتوح ${s.days.openDispute.toArabic()}"),
    )
    val stats = dayCards + listOf(
        Triple("الأجور المدفوعة", s.wagesPaid.amount.toShekels(), null),
        Triple("العمال", s.workers.worked.toArabic(),
            if (s.workers.worked > 0) "من ${s.workers.minDays.toArabic()} إلى ${s.workers.maxDays.toArabic()} أيام" else null),
        Triple("المنشآت النشطة", s.businesses.active.toArabic(), "من ${s.businesses.participating.toArabic()} مشاركة"),
        Triple("حصة الدعم المستحقة", s.supportDue.amount.toShekels(), "المدفوع منها ${s.supportPaid.amount.toShekels()}"),
        Triple("الميزانية المستخدمة", "${s.budget.percent.toArabic()}٪", "من ${s.budget.amount.toShekels()}"),
    )
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        stats.chunked(2).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                row.forEach { (label, value, sub) ->
                    Card(Modifier.weight(1f).heightIn(min = 84.dp)) {
                        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Muted(label)
                            Text(value, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold,
                                color = MaterialTheme.colorScheme.primary)
                            sub?.let { Muted(it) }
                        }
                    }
                }
            }
        }
        if (s.weeks.isNotEmpty()) {
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("الأيام الموثّقة في كل أسبوع", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
                    s.weeks.forEach { w ->
                        DetailLine("الأسبوع ${w.number.toArabic()} · ${formatArabicDate(w.start)}", w.verifiedDays.toArabic())
                    }
                }
            }
        }
    }
}

/**
 * «تعديل البرنامج»: before the start date every field; after it only a later end date and a higher budget (the others
 * are disabled). The server's refusal, with its locked fields, is shown as it comes.
 */
@Composable
internal fun ProgrammeEditScreen(programme: ProgrammeInfo, onBack: () -> Unit, onDone: (String) -> Unit) {
    val repository = remember { AdminProgrammesRepository() }
    var name by remember { mutableStateOf(programme.name) }
    var category by remember { mutableStateOf(programme.category) }
    var start by remember { mutableStateOf(runCatching { LocalDate.parse(programme.startDate.take(10)) }.getOrElse { gazaToday() }) }
    var end by remember { mutableStateOf(runCatching { LocalDate.parse(programme.endDate.take(10)) }.getOrElse { gazaToday() }) }
    var referenceWage by remember { mutableStateOf(Shekels.text(programme.referenceDailyWage.amount)) }
    var supportPerDay by remember { mutableStateOf(Shekels.text(programme.supportPerDay.amount)) }
    var operatingDays by remember { mutableStateOf(programme.operatingDaysPerWeek) }
    var budget by remember { mutableStateOf(Shekels.text(programme.supportBudget.amount)) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val started = ProgrammeEdit.started(programme)

    fun save() {
        val patch = ProgrammeEdit.patch(programme, name, category, start, end, referenceWage, supportPerDay, operatingDays, budget)
        if (patch == null) { error = ProgrammeEdit.AMOUNT_ERROR; return }
        if (patch.isEmpty) { onBack(); return }
        busy = true
        error = null
        scope.launch {
            when (val r = repository.updateProgramme(programme.id, patch)) {
                is AdminResult.Success -> onDone("حُفظ التعديل")
                is AdminResult.Error -> error = ProgrammeEdit.refusal(r.message, r.body)
            }
            busy = false
        }
    }

    Scaffold(topBar = { AdminBackBar("تعديل البرنامج", { if (!busy) onBack() }) }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).imePadding().verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            if (started) NoteBox(ProgrammeEdit.STARTED_NOTE, WathbGoldLight)
            OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("اسم البرنامج") },
                singleLine = true, enabled = !started, modifier = Modifier.fillMaxWidth())
            MenuField("فئة فرص العمل", category, ProgrammeLabels.categories, { category = it }, enabled = !started,
                placeholder = "اختر")
            DateField("تاريخ البداية", start, { start = it }, enabled = !started)
            DateField("تاريخ النهاية", end, { end = it })
            ShekelField("الأجر اليومي المرجعي", referenceWage, enabled = !started) { referenceWage = it }
            ShekelField("حصة الدعم لكل يوم موثّق", supportPerDay, enabled = !started) { supportPerDay = it }
            OperatingDaysStepper(operatingDays, { operatingDays = it }, enabled = !started)
            ShekelField("الميزانية", budget) { budget = it }
            FieldError(error)
            Button(onClick = ::save, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary)
                else Text("حفظ")
            }
        }
    }
}

/** «إضافة منشآت»: from the programme's suggestions (multi-select), each with the weekly cap it will get. */
@Composable
internal fun AddBusinessesScreen(programmeId: Int, operatingDays: Int, onBack: () -> Unit, onDone: (String) -> Unit) {
    val repository = remember { AdminProgrammesRepository() }
    var suggestions by remember { mutableStateOf<Loadable<List<SuggestedBusiness>>>(Loadable.Loading) }
    var selected by remember { mutableStateOf(emptySet<Int>()) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    suspend fun load() {
        suggestions = when (val r = repository.suggestedBusinesses(programmeId)) {
            is AdminResult.Success -> Loadable.Ready(r.data)
            is AdminResult.Error -> Loadable.Failed(r.message)
        }
    }
    LaunchedEffect(programmeId) { load() }

    Scaffold(topBar = { AdminBackBar("إضافة منشآت", { if (!busy) onBack() }) }) { padding ->
        LazyColumn(
            Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            item { androidx.compose.foundation.layout.Spacer(Modifier.size(4.dp)) }
            when (val s = suggestions) {
                Loadable.Loading -> item { WakingLoading() }
                is Loadable.Failed -> item {
                    Column(Modifier.fillMaxWidth().padding(vertical = 48.dp), horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(16.dp)) {
                        Text(s.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyLarge)
                        Button(onClick = { scope.launch { suggestions = Loadable.Loading; load() } }) { Text("إعادة المحاولة") }
                    }
                }
                is Loadable.Ready -> {
                    if (s.data.isEmpty()) item { EmptyLine("لا منشآت مقترحة لهذا البرنامج.") }
                    items(s.data, key = { it.id }) { b ->
                        SuggestionCard(b, b.id in selected, b.capacity * operatingDays) {
                            selected = if (b.id in selected) selected - b.id else selected + b.id
                        }
                    }
                    item { FieldError(error) }
                    item {
                        Button(
                            enabled = !busy && selected.isNotEmpty(), modifier = Modifier.fillMaxWidth(),
                            onClick = {
                                busy = true
                                error = null
                                scope.launch {
                                    when (val r = repository.addBusinesses(programmeId, selected.toList())) {
                                        is AdminResult.Success -> onDone("أُضيفت ${r.data.size.toArabic()} منشآت")
                                        is AdminResult.Error -> error = r.message
                                    }
                                    busy = false
                                }
                            }
                        ) {
                            if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp,
                                color = MaterialTheme.colorScheme.onPrimary)
                            else Text("إضافة ${selected.size.toArabic()} منشآت")
                        }
                    }
                    item { androidx.compose.foundation.layout.Spacer(Modifier.size(16.dp)) }
                }
            }
        }
    }
}
