package com.yawmiyati.app.ui.screens.placements

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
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
import androidx.compose.material3.TimePicker
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.api.PeriodPayResponse
import com.yawmiyati.app.data.api.PlacementCreateRequest
import com.yawmiyati.app.data.placements.PlacementsGate
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.ui.components.Refreshable
import com.yawmiyati.app.ui.utils.digitsOnly
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.formatArabicTime
import com.yawmiyati.app.ui.utils.isoDate
import com.yawmiyati.app.ui.utils.isoTime
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toArabicNumerals
import com.yawmiyati.app.ui.utils.toArabicAmountDisplay
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.HostPlacementViewModel
import com.yawmiyati.app.viewmodels.HostPlacementsViewModel
import com.yawmiyati.app.viewmodels.HostPeriodPaysViewModel
import com.yawmiyati.app.viewmodels.PeriodPayViewModel
import com.yawmiyati.app.viewmodels.PlacementAction
import com.yawmiyati.app.viewmodels.PlacementLogic
import com.yawmiyati.app.viewmodels.SeatViewModel
import java.time.Instant
import java.time.ZoneOffset

// ── «فرص العمل»: the host's placements, above its day opportunities ───────────

@Composable
fun HostPlacementsSection(onOpen: (placementId: Int) -> Unit, onCreate: () -> Unit,
                          viewModel: HostPlacementsViewModel = viewModel(key = "host_placements")) {
    val rules by AppRules.current.collectAsState()
    if (!PlacementsGate.enabled(rules)) return
    val state by viewModel.state.collectAsState()
    LaunchedEffect(Unit) { viewModel.load() }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text("فرص العمل الممتدة", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
            TextButton(onClick = onCreate) { Text("نشر فرصة عمل ممتدة") }
        }
        if (state.placements.isEmpty() && !state.loading) Muted("لا فرص عمل ممتدة بعد. تُنشر داخل برنامج تشغيل ممتد تشارك فيه منشأتك.")
        state.placements.forEach { p ->
            Card(onClick = { onOpen(p.id) }, modifier = Modifier.fillMaxWidth()) {
                Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text(p.title, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                        SmallBadge(p.statusDisplay, periodColor(if (p.status == "CANCELLED") "LATE" else "OPEN"))
                    }
                    Muted("من ${formatArabicDate(p.startDate)} إلى ${formatArabicDate(p.endDate)} · المقاعد ${p.seatsHeld.toArabic()} / ${p.seatCount.toArabic()}")
                }
            }
        }
        HorizontalDivider()
    }
}

// ── «الأجور»: the period pays, each paid with one transfer ───────────────────

@Composable
fun HostPeriodPaysSection(onOpenPeriod: (periodPayId: Int) -> Unit, viewModel: HostPeriodPaysViewModel = viewModel(key = "host_period_pays")) {
    val rules by AppRules.current.collectAsState()
    if (!PlacementsGate.enabled(rules)) return
    val pays by viewModel.pays.collectAsState()
    LaunchedEffect(Unit) { viewModel.load() }
    val shown = pays.filter { it.status != "VERIFIED" }
    if (shown.isEmpty()) return
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("أجور فرص العمل الممتدة", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
        Muted("يُدفع أجر الفترة كاملًا بتحويل واحد ورقم عملية واحد، لا يومًا بيوم.")
        shown.forEach { pp ->
            PeriodPayCard(pp) {
                Muted(pp.placementTitle)
                if (pp.payable) Button(onClick = { onOpenPeriod(pp.id) }, modifier = Modifier.fillMaxWidth()) { Text("تحويل أجر الفترة") }
                else TextButton(onClick = { onOpenPeriod(pp.id) }) { Text("تفاصيل الفترة") }
            }
        }
        HorizontalDivider()
    }
}

// ── posting a placement inside a programme ───────────────────────────────────

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun PlacementCreateScreen(onBack: () -> Unit, onCreated: (placementId: Int) -> Unit, viewModel: HostPlacementsViewModel = viewModel(key = "host_placements")) {
    val action by viewModel.action.collectAsState()
    val created by viewModel.created.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    PlacementActionEffect(action, snackbar, { viewModel.resetAction() })
    LaunchedEffect(created) { created?.let { viewModel.createdShown(); onCreated(it.id) } }
    val rules = PlacementsGate.rules()
    val specialities = rules.options("speciality")

    var title by rememberSaveable { mutableStateOf("") }
    var description by rememberSaveable { mutableStateOf("") }
    var city by rememberSaveable { mutableStateOf("") }
    var address by rememberSaveable { mutableStateOf("") }
    var speciality by rememberSaveable { mutableStateOf("") }
    var startDate by rememberSaveable { mutableStateOf("") }
    var endDate by rememberSaveable { mutableStateOf("") }
    var weekdays by rememberSaveable { mutableStateOf(listOf(6, 0, 1, 2, 3)) }
    var startTime by rememberSaveable { mutableStateOf("08:00") }
    var endTime by rememberSaveable { mutableStateOf("15:00") }
    var wage by rememberSaveable { mutableStateOf("") }
    var seats by rememberSaveable { mutableStateOf("1") }
    var picking by remember { mutableStateOf<String?>(null) }  // "start" | "end" | "start_time" | "end_time"
    var error by remember { mutableStateOf<String?>(null) }

    val dateState = rememberDatePickerState()
    val timeState = rememberTimePickerState(is24Hour = false)
    when (picking) {
        "start", "end" -> DatePickerDialog(
            onDismissRequest = { picking = null },
            confirmButton = {
                TextButton(onClick = {
                    dateState.selectedDateMillis?.let { millis ->
                        val d = Instant.ofEpochMilli(millis).atZone(ZoneOffset.UTC).toLocalDate()
                        val iso = isoDate(d.year, d.monthValue, d.dayOfMonth)
                        if (picking == "start") startDate = iso else endDate = iso
                    }
                    picking = null
                }) { Text("موافق") }
            },
            dismissButton = { TextButton(onClick = { picking = null }) { Text("إلغاء") } }
        ) { DatePicker(state = dateState) }
        "start_time", "end_time" -> AlertDialog(
            onDismissRequest = { picking = null },
            title = { Text(if (picking == "start_time") "وقت البدء" else "وقت الانتهاء") },
            text = { TimePicker(state = timeState) },
            confirmButton = {
                TextButton(onClick = {
                    val iso = isoTime(timeState.hour, timeState.minute)
                    if (picking == "start_time") startTime = iso else endTime = iso
                    picking = null
                }) { Text("موافق") }
            },
            dismissButton = { TextButton(onClick = { picking = null }) { Text("إلغاء") } }
        )
    }

    Scaffold(
        topBar = { TopAppBar(title = { Text("نشر فرصة عمل ممتدة") }, navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع") } }) },
        snackbarHost = { SnackbarHost(snackbar) }
    ) { padding ->
        Column(modifier = Modifier.fillMaxSize().padding(padding).padding(16.dp).imePadding().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Muted("تُنشر داخل برنامج التشغيل الممتد الذي تشارك فيه منشأتك، ضمن مدته وحدود ساعاته. الأجر يومي؛ يُدفع عن الفترة كاملة بعد نهايتها.")
            OutlinedTextField(value = title, onValueChange = { title = it.take(300) }, label = { Text("عنوان فرصة العمل الممتدة") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = description, onValueChange = { description = it }, label = { Text("الوصف") }, minLines = 2, modifier = Modifier.fillMaxWidth())
            if (specialities.isNotEmpty()) {
                Text("التخصص", style = MaterialTheme.typography.labelLarge)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    specialities.forEach { (value, label) -> FilterChip(selected = speciality == value, onClick = { speciality = if (speciality == value) "" else value }, label = { Text(label) }) }
                }
            }
            OutlinedTextField(value = city, onValueChange = { city = it.take(100) }, label = { Text("المدينة") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = address, onValueChange = { address = it.take(500) }, label = { Text("العنوان") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { picking = "start" }, modifier = Modifier.weight(1f)) { Text(if (startDate.isBlank()) "تاريخ البداية" else formatArabicDate(startDate)) }
                OutlinedButton(onClick = { picking = "end" }, modifier = Modifier.weight(1f)) { Text(if (endDate.isBlank()) "تاريخ النهاية" else formatArabicDate(endDate)) }
            }
            Text("أيام العمل في الأسبوع", style = MaterialTheme.typography.labelLarge)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                PlacementLogic.WEEK_ORDER.forEach { d ->
                    val name = PlacementLogic.WEEKDAYS.first { it.first == d }.second
                    FilterChip(selected = d in weekdays, onClick = { weekdays = if (d in weekdays) weekdays - d else weekdays + d }, label = { Text(name) })
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { picking = "start_time" }, modifier = Modifier.weight(1f)) { Text("من ${formatArabicTime(startTime)}") }
                OutlinedButton(onClick = { picking = "end_time" }, modifier = Modifier.weight(1f)) { Text("إلى ${formatArabicTime(endTime)}") }
            }
            OutlinedTextField(value = wage, onValueChange = { wage = it.digitsOnly().take(6) }, label = { Text("الأجر اليومي (بالشيكل)") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth())
            OutlinedTextField(value = seats, onValueChange = { seats = it.digitsOnly().take(3) }, label = { Text("عدد المقاعد") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth())
            wage.toLongOrNull()?.takeIf { it > 0 }?.let { w ->
                Muted("تقدير شهري للاطلاع فقط: ${(w * weekdays.size * 52 / 12).toArabic()} ₪")
            }
            error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            Button(onClick = {
                val problem = PlacementLogic.placementFormError(title, startDate, endDate, weekdays, startTime, endTime, wage.toLongOrNull(), seats.toIntOrNull())
                if (problem != null) { error = problem; return@Button }
                error = null
                viewModel.create(PlacementCreateRequest(
                    title = title.trim(), description = description.trim(), speciality = speciality.ifBlank { null },
                    locationAddress = address.trim(), locationCity = city.trim(), startDate = startDate, endDate = endDate,
                    workingWeekdays = weekdays.sorted(), startTime = startTime, endTime = endTime,
                    dailyWage = wage.toLong() * 100, seatCount = seats.toInt()))
            }, enabled = action !is PlacementAction.Loading, modifier = Modifier.fillMaxWidth()) { Text("حفظ المسودة") }
            Muted("تُحفظ مسودة أولًا، ثم تُنشر من صفحتها فتراها العاملات والعمال على قائمة البرنامج.")
        }
    }
}

// ── one placement as its host sees it: terms, applicants, seats ───────────────

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HostPlacementScreen(placementId: Int, onBack: () -> Unit, onOpenSeat: (seatId: Int) -> Unit, viewModel: HostPlacementViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val action by viewModel.action.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var cancelling by remember { mutableStateOf(false) }
    LaunchedEffect(placementId) { viewModel.load(placementId) }
    PlacementActionEffect(action, snackbar, { viewModel.resetAction() }) { cancelling = false }
    val busy = action is PlacementAction.Loading
    val p = state.placement
    if (cancelling) ReasonDialog("إلغاء فرصة العمل الممتدة", "تُلغى قبل بدايتها وقبل قبول أي مقعد.", "إلغاء الفرصة", required = false, isLoading = busy,
        onDismiss = { cancelling = false }) { viewModel.cancel(placementId, it) }

    Scaffold(
        topBar = { TopAppBar(title = { Text(PLACEMENT_KIND) }, navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع") } }) },
        snackbarHost = { SnackbarHost(snackbar) }
    ) { padding ->
        Refreshable(isRefreshing = false, onRefresh = { viewModel.load(placementId) }, modifier = Modifier.padding(padding)) {
            when {
                state.loading -> LoadingIndicator()
                p == null -> ErrorMessage(message = state.error ?: "غير موجود", onRetry = { viewModel.load(placementId) })
                else -> Column(modifier = Modifier.fillMaxSize().padding(16.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(p.title, style = MaterialTheme.typography.headlineSmall)
                    SmallBadge(p.statusDisplay, periodColor(if (p.status == "CANCELLED") "LATE" else "OPEN"))
                    PlacementTerms(p)
                    if (p.status == "DRAFT") {
                        Button(onClick = { viewModel.publish(placementId) }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("نشر فرصة العمل الممتدة") }
                        Muted("بعد النشر تراها العاملات والعمال على قائمة البرنامج ويتقدّمون لها.")
                    }
                    if (p.status in listOf("DRAFT", "PUBLISHED")) {
                        OutlinedButton(onClick = { cancelling = true }, enabled = !busy, modifier = Modifier.fillMaxWidth(),
                            colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)) { Text("إلغاء الفرصة") }
                    }
                    HorizontalDivider()
                    Text("المتقدّمون", style = MaterialTheme.typography.titleMedium)
                    if (state.applications.isEmpty()) Muted("لا طلبات بعد.")
                    state.applications.forEach { a ->
                        Card(modifier = Modifier.fillMaxWidth()) {
                            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                    Text(a.workerName.ifBlank { "عامل" }, style = MaterialTheme.typography.titleSmall)
                                    SmallBadge(a.statusDisplay, periodColor(if (a.status == "REJECTED") "LATE" else if (a.status == "OFFERED") "AWAITING_ACK" else "OPEN"))
                                }
                                if (a.coverNote.isNotBlank()) Muted(a.coverNote)
                                if (a.status == "PENDING") Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    Button(onClick = { viewModel.offer(placementId, a.id) }, enabled = !busy && p.seatsHeld < p.seatCount, modifier = Modifier.weight(1f)) { Text("عرض مقعد") }
                                    OutlinedButton(onClick = { viewModel.reject(placementId, a.id) }, enabled = !busy, modifier = Modifier.weight(1f)) { Text("رفض") }
                                }
                            }
                        }
                    }
                    HorizontalDivider()
                    Text("المقاعد", style = MaterialTheme.typography.titleMedium)
                    if (state.seats.isEmpty()) Muted("لا مقاعد بعد.")
                    state.seats.forEach { s ->
                        Card(onClick = { onOpenSeat(s.id) }, modifier = Modifier.fillMaxWidth()) {
                            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                    Text(s.workerName.ifBlank { "عامل" }, style = MaterialTheme.typography.titleSmall)
                                    SmallBadge(s.statusDisplay, periodColor(if (s.status == "PAUSED_UNPAID") "LATE" else "OPEN"))
                                }
                                Muted("أيام أُنشئت ${s.daysGenerated.toArabic()} · غياب ${s.daysAbsent.toArabic()}")
                            }
                        }
                    }
                }
            }
        }
    }
}

// ── the seat as its host sees it: confirm days, absences, termination, the period's pay ──

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HostSeatScreen(seatId: Int, onBack: () -> Unit, onOpenDay: (assignmentId: String, workerPhone: String, status: String) -> Unit,
                   onOpenPeriod: (periodPayId: Int) -> Unit, viewModel: SeatViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val action by viewModel.action.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var terminating by remember { mutableStateOf(false) }
    var extending by remember { mutableStateOf<PeriodPayResponse?>(null) }
    LaunchedEffect(seatId) { viewModel.load(seatId) }
    PlacementActionEffect(action, snackbar, { viewModel.resetAction() }) { terminating = false; extending = null }
    val busy = action is PlacementAction.Loading
    val seat = state.seat
    val absences = state.absences
    if (terminating) ReasonDialog("طلب إنهاء المقعد", "يُرسل الطلب إلى المؤسسة ويقرر فيه مدير البرنامج. الجهة المستضيفة لا تنهي المقعد بنفسها، ويستمر المقعد حتى القرار.",
        "إرسال الطلب", required = false, isLoading = busy, onDismiss = { terminating = false }) { viewModel.requestTermination(seatId, it) }
    extending?.let { pp -> ExtensionRequestDialog(pp, isLoading = busy, onDismiss = { extending = null }) { kind, until, note -> viewModel.requestExtension(seatId, pp.id, kind, until, note) } }

    Scaffold(
        topBar = { TopAppBar(title = { Text("مقعد في فرصة عمل ممتدة") }, navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع") } }) },
        snackbarHost = { SnackbarHost(snackbar) }
    ) { padding ->
        Refreshable(isRefreshing = false, onRefresh = { viewModel.load(seatId) }, modifier = Modifier.padding(padding)) {
            when {
                state.loading -> LoadingIndicator()
                seat == null -> ErrorMessage(message = state.error ?: "المقعد غير موجود.", onRetry = { viewModel.load(seatId) })
                else -> Column(modifier = Modifier.fillMaxSize().padding(16.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(seat.placementTitle, style = MaterialTheme.typography.headlineSmall)
                    Text("العامل: ${seat.workerName.ifBlank { "عامل" }}", style = MaterialTheme.typography.bodyLarge)
                    SmallBadge(seat.statusDisplay, periodColor(if (seat.status == "PAUSED_UNPAID") "LATE" else "OPEN"))
                    if (seat.status == "PAUSED_UNPAID") NoteBox("المقعد متوقف لتأخر أجر الفترة. سجّل الدفع ليستأنف العامل عمله؛ الأيام الفائتة أثناء التوقف لا تُحتسب.", error = true)
                    if (seat.endReason.isNotBlank()) NoteBox(seat.endReason)
                    if (seat.status == "OFFERED") Muted("العرض بانتظار ردّ العامل.")

                    if (state.days.isNotEmpty()) {
                        HorizontalDivider()
                        Text("أيام العمل", style = MaterialTheme.typography.titleMedium)
                        Muted("افتح اليوم لتأكيد إتمامه. أجر الأيام المسجَّلة يُدفع عن الفترة كاملة.")
                        state.days.sortedByDescending { it.workDate }.forEach { day ->
                            SeatDayRow(day, onOpen = { onOpenDay(day.assignmentId, "", day.assignmentStatus) })
                        }
                    }

                    if (absences != null && absences.absences.isNotEmpty()) {
                        HorizontalDivider()
                        Text("الغياب", style = MaterialTheme.typography.titleMedium)
                        absences.absences.forEach { a ->
                            Muted("${formatArabicDate(a.workDate)}: " + if (a.excused) "بعذر (${a.excuseKindDisplay}${if (a.excuseNote.isNotBlank()) "، ${a.excuseNote}" else ""})" else "بلا عذر")
                        }
                        Muted("غياب متتالٍ بلا عذر: ${absences.unexcusedStreak.size.toArabic()} من ${absences.absenceThresholdDays.toArabic()} يلزم لطلب الإنهاء.")
                        absences.terminationRequests.forEach { r -> Muted("طلب إنهاء ${formatArabicDate(r.createdAt)}: ${r.statusDisplay}${if (r.decisionNote.isNotBlank()) " · ${r.decisionNote}" else ""}") }
                        if (absences.mayRequestTermination) OutlinedButton(onClick = { terminating = true }, enabled = !busy, modifier = Modifier.fillMaxWidth(),
                            colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)) { Text("طلب إنهاء المقعد") }
                    }

                    if (state.periodPays.isNotEmpty()) {
                        HorizontalDivider()
                        Text("أجور الفترات", style = MaterialTheme.typography.titleMedium)
                        state.periodPays.sortedByDescending { it.periodStart }.forEach { pp ->
                            PeriodPayCard(pp) {
                                if (pp.payable) Button(onClick = { onOpenPeriod(pp.id) }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("تحويل أجر الفترة") }
                                if (pp.canAskExtension) OutlinedButton(onClick = { extending = pp }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("طلب تمديد موعد الدفع") }
                                if (pp.status == "DISPUTED" || pp.awaitsWorker) TextButton(onClick = { onOpenPeriod(pp.id) }) { Text("تفاصيل الفترة") }
                            }
                        }
                    }
                }
            }
        }
    }
}

// ── «أجر الفترة»: one transfer, one transaction number ────────────────────────

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PeriodPayScreen(periodPayId: Int, onBack: () -> Unit, viewModel: PeriodPayViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val action by viewModel.action.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var reference by rememberSaveable { mutableStateOf("") }
    var confirming by remember { mutableStateOf(false) }
    var extending by remember { mutableStateOf(false) }
    LaunchedEffect(periodPayId) { viewModel.load(periodPayId) }
    PlacementActionEffect(action, snackbar, { viewModel.resetAction() }) { confirming = false; extending = false }
    val busy = action is PlacementAction.Loading
    val pay = state.pay
    if (confirming && pay != null) AlertDialog(
        onDismissRequest = { confirming = false },
        title = { Text("حوّلت أجر الفترة") },
        text = { Text("تؤكد أنك حوّلت ${pay.totalAmountDisplay.toArabicAmountDisplay()} كاملًا إلى محفظة العامل برقم العملية ${reference.trim().toArabicNumerals()}. يصل العامل إشعار ليؤكد الاستلام مرة واحدة عن الفترة كلها.") },
        confirmButton = { Button(onClick = { viewModel.declare(periodPayId, reference) }, enabled = !busy) { Text("تأكيد") } },
        dismissButton = { TextButton(onClick = { confirming = false }) { Text("إلغاء") } }
    )
    if (extending && pay != null) ExtensionRequestDialog(pay, isLoading = busy, onDismiss = { extending = false }) { kind, until, note -> viewModel.requestExtension(periodPayId, kind, until, note) }

    Scaffold(
        topBar = { TopAppBar(title = { Text("أجر الفترة") }, navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع") } }) },
        snackbarHost = { SnackbarHost(snackbar) }
    ) { padding ->
        Refreshable(isRefreshing = false, onRefresh = { viewModel.load(periodPayId) }, modifier = Modifier.padding(padding)) {
            when {
                state.loading -> LoadingIndicator()
                pay == null -> ErrorMessage(message = state.error ?: "غير موجود", onRetry = { viewModel.load(periodPayId) })
                else -> Column(modifier = Modifier.fillMaxSize().padding(16.dp).imePadding().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    PeriodPayCard(pay)
                    Text("الأيام", style = MaterialTheme.typography.titleMedium)
                    pay.days.orEmpty().forEach { d ->
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                            Text(formatArabicDate(d.workDate), style = MaterialTheme.typography.bodyMedium)
                            Muted("${d.amountDisplay.toArabicAmountDisplay()} · ${d.wageStatusDisplay}${d.dispute?.let { " · نزاع: ${it.statusDisplay}" } ?: ""}")
                        }
                    }
                    HorizontalDivider()
                    when {
                        pay.payable -> {
                            Text("تحويل أجر الفترة", style = MaterialTheme.typography.titleMedium)
                            Muted("حوّل المبلغ كاملًا من محفظتك إلى محفظة العامل المجمّدة للمقعد" +
                                (pay.payeeWalletLast4.takeIf { it.isNotBlank() }?.let { " (•••• ${it.toArabicNumerals()}، ${pay.payeeWalletProvider.toLocalPhone()})" } ?: "") +
                                "، ثم سجّل رقم العملية هنا. يُعلَن الدفع عن أيام الفترة كلها بعملية واحدة.")
                            OutlinedTextField(value = reference, onValueChange = { reference = it.take(200) }, label = { Text("رقم العملية") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                            Button(onClick = { confirming = true }, enabled = !busy && reference.isNotBlank(), modifier = Modifier.fillMaxWidth()) { Text("حوّلت أجر الفترة") }
                            if (pay.canAskExtension) OutlinedButton(onClick = { extending = true }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("طلب تمديد موعد الدفع") }
                        }
                        pay.awaitsWorker -> NoteBox("سُجِّل الدفع برقم العملية ${pay.transactionReference.toArabicNumerals()}. بانتظار تأكيد العامل مرة واحدة عن الفترة كلها.")
                        pay.status == "DISPUTED" -> NoteBox("أبلغ العامل أن الأجر ناقص أو لم يصل. يحسم مشرف وَثْب نزاع أيام الفترة.", error = true)
                        pay.status == "VERIFIED" -> NoteBox("أكّد العامل استلام أجر الفترة. أيامها الآن موثّقة.")
                        pay.status == "OPEN" -> NoteBox("الفترة جارية: يُجمع أجر أيامها المسجَّلة، وتُغلق بعد نهايتها.")
                    }
                }
            }
        }
    }
}
