package com.yawmiyati.app.ui.screens.admin.programmes

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.RadioButtonUnchecked
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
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
import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.admin.ProgrammeDetailRules
import com.yawmiyati.app.data.admin.ProgrammeField
import com.yawmiyati.app.data.admin.ProgrammeFlags
import com.yawmiyati.app.data.admin.ProgrammeForm
import com.yawmiyati.app.data.admin.ProgrammeLabels
import com.yawmiyati.app.data.admin.ProgrammeStep
import com.yawmiyati.app.data.admin.Shekels
import com.yawmiyati.app.data.api.InstitutionRow
import com.yawmiyati.app.data.api.SuggestedBusiness
import com.yawmiyati.app.ui.screens.admin.AdminBackBar
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.reserve.DetailLine
import com.yawmiyati.app.ui.screens.admin.reserve.EmptyLine
import com.yawmiyati.app.ui.screens.admin.reserve.MenuField
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.screens.admin.reserve.SectionHeading
import com.yawmiyati.app.ui.screens.admin.reserve.ShekelField
import com.yawmiyati.app.ui.screens.admin.reserve.WakingLoading
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.viewmodels.Loadable
import com.yawmiyati.app.viewmodels.ProgrammesViewModel
import kotlinx.coroutines.launch

/** «البرامج»: every programme with its stage (from the API), institution and category, and «برنامج جديد». */
@Composable
internal fun ProgrammesScreen(
    onBack: () -> Unit,
    onOpen: (ProgrammesRoute) -> Unit,
    viewModel: ProgrammesViewModel = viewModel(),
) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    ReserveScaffold(
        title = "البرامج", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
        actions = {
            TextButton(onClick = { onOpen(ProgrammesRoute.NewProgramme()) }) {
                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                Text("برنامج جديد")
            }
        }
    ) { rows ->
        if (rows.isEmpty()) item { EmptyLine("لا برامج بعد. أنشئ أول برنامج.") }
        items(rows, key = { it.id }) { p -> ProgrammeRow(p) { onOpen(ProgrammesRoute.Programme(p.id, p.name)) } }
    }
}

/** A suggested business, chosen or not, with the weekly cap it will get. */
@Composable
internal fun SuggestionCard(b: SuggestedBusiness, chosen: Boolean, weeklyCap: Int, onToggle: () -> Unit) {
    Card(onClick = onToggle, modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.padding(14.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Top) {
            Icon(
                if (chosen) Icons.Filled.CheckCircle else Icons.Filled.RadioButtonUnchecked, contentDescription = null,
                tint = if (chosen) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
            )
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(b.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
                Muted("القدرة: ${b.capacity.toArabic()} في اليوم · أيام مدعومة في آخر ٣٠ يومًا: ${b.supportedDays30.toArabic()}")
                Text("السقف الأسبوعي: ${weeklyCap.toArabic()} يومًا", style = MaterialTheme.typography.bodySmall,
                    fontWeight = FontWeight.Medium, color = MaterialTheme.colorScheme.primary)
            }
        }
    }
}

/** «برنامج جديد» in four steps (ProgrammeForm); the businesses are added right after the programme is created. */
@Composable
internal fun ProgrammeWizardScreen(nonce: Long, onBack: () -> Unit, onDone: (String) -> Unit) {
    val repository = remember(nonce) { AdminProgrammesRepository() }
    var form by remember(nonce) { mutableStateOf(ProgrammeForm.new(gazaToday())) }
    var institutions by remember(nonce) { mutableStateOf<Loadable<List<InstitutionRow>>>(Loadable.Loading) }
    var suggestions by remember(nonce) { mutableStateOf<Loadable<Unit>?>(null) }
    var busy by remember(nonce) { mutableStateOf(false) }
    var error by remember(nonce) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val wathbPaysEnabled by ProgrammeFlags.wathbPaysEnabled.collectAsState()
    val rules by AppRules.current.collectAsState()

    suspend fun loadInstitutions() {
        institutions = when (val r = repository.institutions()) {
            is AdminResult.Success -> Loadable.Ready(r.data)
            is AdminResult.Error -> Loadable.Failed(r.message)
        }
    }

    suspend fun loadSuggestions() {
        suggestions = Loadable.Loading
        val f = form
        suggestions = when (val r = repository.suggestedBusinesses(f.category, f.startDate.toString(), f.endDate.toString())) {
            is AdminResult.Success -> { form = form.withSuggestions(r.data); Loadable.Ready(Unit) }
            is AdminResult.Error -> Loadable.Failed(r.message)
        }
    }

    fun go(delta: Int) {
        error = null
        val next = form.go(delta)
        val moved = next.step != form.step
        form = next
        if (moved && next.step == ProgrammeStep.BUSINESSES) scope.launch { loadSuggestions() }
    }

    fun create() {
        val request = form.request ?: return
        busy = true
        error = null
        scope.launch {
            val programme = when (val r = repository.createProgramme(request)) {
                is AdminResult.Success -> r.data
                is AdminResult.Error -> {
                    form = form.applyServerErrors(r.body)
                    error = r.message
                    busy = false
                    return@launch
                }
            }
            val ids = form.selected.toList()
            if (ids.isNotEmpty()) {
                val added = repository.addBusinesses(programme.id, ids)
                if (added is AdminResult.Error) {
                    busy = false
                    onDone(ProgrammeDetailRules.addFailedMessage(programme.name, added.message))
                    return@launch
                }
            }
            busy = false
            onDone(ProgrammeDetailRules.createdMessage(programme.name, ids.size))
        }
    }

    LaunchedEffect(nonce) { loadInstitutions() }
    BackHandler(enabled = busy) {}  // not while it is being created

    Scaffold(topBar = { AdminBackBar("برنامج جديد", { if (!busy) onBack() }) }) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).imePadding()) {
            StepBar(form.step)
            Column(
                Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(20.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                key(rules) {  // the server's sectors and labels, once loaded
                    when (form.step) {
                        ProgrammeStep.BASICS -> Basics(form, { form = it }, institutions, wathbPaysEnabled) {
                            scope.launch { institutions = Loadable.Loading; loadInstitutions() }
                        }
                        ProgrammeStep.MONEY -> Money(form) { form = it }
                        ProgrammeStep.BUSINESSES -> Businesses(form, suggestions, { form = form.toggle(it) }) {
                            scope.launch { loadSuggestions() }
                        }
                        ProgrammeStep.REVIEW -> Review(form)
                    }
                }
                FieldError(error)
            }
            Surface(tonalElevation = 3.dp) {
                Row(Modifier.fillMaxWidth().padding(16.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (form.step != ProgrammeStep.BASICS) {
                        OutlinedButton(onClick = { go(-1) }, enabled = !busy, modifier = Modifier.weight(1f)) { Text("السابق") }
                    }
                    if (form.step == ProgrammeStep.REVIEW) {
                        Button(onClick = ::create, enabled = !busy && form.request != null, modifier = Modifier.weight(1f)) {
                            if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp,
                                color = MaterialTheme.colorScheme.onPrimary)
                            else Text("إنشاء البرنامج")
                        }
                    } else {
                        Button(onClick = { go(1) }, modifier = Modifier.weight(1f)) { Text("التالي") }
                    }
                }
            }
        }
    }
}

@Composable
private fun StepBar(step: ProgrammeStep) {
    Surface(tonalElevation = 1.dp) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            ProgrammeStep.entries.forEach { s ->
                Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Box(
                        Modifier.fillMaxWidth().height(4.dp).background(
                            if (s.ordinal <= step.ordinal) MaterialTheme.colorScheme.primary
                            else MaterialTheme.colorScheme.outlineVariant,
                            RoundedCornerShape(2.dp)
                        )
                    )
                    Text(
                        s.title, style = MaterialTheme.typography.labelSmall,
                        fontWeight = if (s == step) FontWeight.Bold else FontWeight.Normal,
                        color = if (s == step) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            }
        }
    }
}

@Composable
private fun Basics(
    form: ProgrammeForm,
    onChange: (ProgrammeForm) -> Unit,
    institutions: Loadable<List<InstitutionRow>>,
    wathbPaysEnabled: Boolean,
    onRetry: () -> Unit,
) {
    OutlinedTextField(value = form.name, onValueChange = { onChange(form.withName(it)) }, label = { Text("اسم البرنامج") },
        singleLine = true, modifier = Modifier.fillMaxWidth())
    FieldError(form.shown(ProgrammeField.NAME))
    when (institutions) {
        is Loadable.Ready -> {
            val list = institutions.data
            MenuField(
                "المؤسسة", form.institution?.id?.toString().orEmpty(), list.map { it.id.toString() to it.name },
                { id -> onChange(form.withInstitution(list.firstOrNull { it.id.toString() == id }?.ref)) },
                placeholder = "اختر المؤسسة"
            )
            if (list.isEmpty()) NoteBox("لا مؤسسات بعد. أنشئ مؤسسة من «المؤسسات» أولًا.", WathbGoldLight)
        }
        is Loadable.Failed -> Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(institutions.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
            TextButton(onClick = onRetry) { Text("إعادة المحاولة") }
        }
        Loadable.Loading -> Box(Modifier.heightIn(max = 140.dp)) { WakingLoading() }
    }
    FieldError(form.shown(ProgrammeField.INSTITUTION))
    MenuField("مسار التمويل", form.fundingPath,
        ProgrammeLabels.fundingPaths.filter { it.first in form.allowedFundingPaths }, { onChange(form.withFundingPath(it)) })
    if (form.institution?.kind == "WATHB_FUND") {
        Muted("برامج صندوق وَثْب مسارها «صندوق وَثْب» فقط.")
    } else if (wathbPaysEnabled) {
        MenuField("من يدفع للمنشآت", form.payer, ProgrammeLabels.payers, { onChange(form.withPayer(it)) })
        Muted(
            if (form.payer == "WATHB")
                "تحوّل المؤسسة ميزانية الدعم كاملة إلى وَثْب قبل البداية، ويدفع وَثْب لكل منشأة يوميًا من رصيد البرنامج. لا يجري البرنامج حتى يغطي الوارد الميزانية."
            else "تدفع المؤسسة حصتها لكل منشأة كل أسبوع، ووَثْب لا يلمس المال."
        )
        FieldError(form.shown(ProgrammeField.PAYER))
    } else {
        Muted("في الحالتين تدفع المؤسسة حصتها لكل منشأة كل أسبوع، ووَثْب لا يلمس المال.")
    }
    FieldError(form.shown(ProgrammeField.FUNDING_PATH))
    MenuField("فئة فرص العمل", form.category, ProgrammeLabels.categories, { onChange(form.withCategory(it)) },
        placeholder = "اختر الفئة")
    FieldError(form.shown(ProgrammeField.CATEGORY))
}

@Composable
private fun Money(form: ProgrammeForm, onChange: (ProgrammeForm) -> Unit) {
    DateField("تاريخ البداية", form.startDate, { onChange(form.withStart(it)) })
    DateField("تاريخ النهاية", form.endDate, { onChange(form.withEnd(it)) })
    FieldError(form.shown(ProgrammeField.END_DATE) ?: form.shown(ProgrammeField.START_DATE))
    ShekelField("الأجر اليومي المرجعي", form.referenceWage) { onChange(form.withReferenceWage(it)) }
    FieldError(form.shown(ProgrammeField.REFERENCE_WAGE))
    ShekelField("حصة الدعم لكل يوم موثّق", form.supportPerDay) { onChange(form.withSupportPerDay(it)) }
    FieldError(form.shown(ProgrammeField.SUPPORT_PER_DAY))
    OperatingDaysStepper(form.operatingDays, { onChange(form.withOperatingDays(it)) })
    FieldError(form.shown(ProgrammeField.OPERATING_DAYS))
    ShekelField("الميزانية", form.budget) { onChange(form.withBudget(it)) }
    FieldError(form.shown(ProgrammeField.BUDGET))
}

@Composable
private fun Businesses(form: ProgrammeForm, state: Loadable<Unit>?, onToggle: (Int) -> Unit, onRetry: () -> Unit) {
    Text(
        "منشآت موثّقة من فئة «${ProgrammeLabels.category(form.category)}» لها قدرة وليست في برنامج آخر في الفترة نفسها، الأقل أيامًا مدعومة أولًا. اختر ما تريد، ويمكن الإضافة لاحقًا من صفحة البرنامج.",
        style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant
    )
    when (state) {
        null, Loadable.Loading -> WakingLoading()
        is Loadable.Failed -> Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(state.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
            TextButton(onClick = onRetry) { Text("إعادة المحاولة") }
        }
        is Loadable.Ready -> {
            if (form.suggestions.isEmpty()) NoteBox("لا منشآت مقترحة لهذه الفئة والفترة.", WathbGoldLight)
            form.suggestions.forEach { b ->
                SuggestionCard(b, b.id in form.selected, form.weeklyCap(b.capacity)) { onToggle(b.id) }
            }
        }
    }
}

@Composable
private fun Review(form: ProgrammeForm) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            DetailLine("الاسم", form.name.trim())
            DetailLine("المؤسسة", form.institution?.name ?: "—")
            DetailLine("مسار التمويل", ProgrammeLabels.fundingPath(form.fundingPath))
            if (form.fundingPath != "FUND") DetailLine("من يدفع للمنشآت", ProgrammeLabels.payer(form.payer))
            DetailLine("الفئة", ProgrammeLabels.category(form.category))
            DetailLine("المدة", "من ${formatArabicDate(form.startDate.toString())} إلى ${formatArabicDate(form.endDate.toString())}")
            DetailLine("الأجر المرجعي", Shekels.display(form.referenceWageAgorot))
            DetailLine("حصة الدعم لليوم", Shekels.display(form.supportPerDayAgorot))
            DetailLine("أيام التشغيل", "${form.operatingDays.toArabic()} في الأسبوع")
            DetailLine("الميزانية", Shekels.display(form.budgetAgorot))
            DetailLine("الأهلية", "مفتوح لكل عامل موثّق")
        }
    }
    SectionHeading("المنشآت (${form.selected.size.toArabic()})")
    val chosen = form.suggestions.filter { it.id in form.selected }
    if (chosen.isEmpty()) NoteBox("لم تختر منشآت. يمكنك إضافتها من صفحة البرنامج.", WathbGoldLight)
    chosen.forEach { b -> DetailLine(b.name, "سقف ${form.weeklyCap(b.capacity).toArabic()} يومًا في الأسبوع") }
}
