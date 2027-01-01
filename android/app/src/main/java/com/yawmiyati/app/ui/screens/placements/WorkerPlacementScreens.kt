package com.yawmiyati.app.ui.screens.placements

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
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
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.api.AbsenceResponse
import com.yawmiyati.app.data.api.PeriodPayResponse
import com.yawmiyati.app.data.api.PlacementResponse
import com.yawmiyati.app.data.api.SeatResponse
import com.yawmiyati.app.data.placements.PlacementsGate
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.ui.components.Refreshable
import com.yawmiyati.app.ui.components.rememberWageAcknowledgeGate
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.formatArabicTime
import com.yawmiyati.app.ui.utils.ltrIsolated
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toShekels
import com.yawmiyati.app.viewmodels.PeriodViewer
import com.yawmiyati.app.viewmodels.PlacementAction
import com.yawmiyati.app.viewmodels.PlacementLogic
import com.yawmiyati.app.viewmodels.SeatViewModel
import com.yawmiyati.app.viewmodels.WorkerPlacementsViewModel

/** The snackbar and the reset after one action, shared by the placement screens. */
@Composable
fun PlacementActionEffect(action: PlacementAction, snackbar: SnackbarHostState, onReset: () -> Unit, onDone: () -> Unit = {}) {
    LaunchedEffect(action) {
        when (action) {
            is PlacementAction.Done -> { if (action.message.isNotBlank()) snackbar.showSnackbar(action.message); onReset(); onDone() }
            is PlacementAction.Error -> { snackbar.showSnackbar(action.message); onReset() }
            else -> {}
        }
    }
}

// ── «الرئيسية»: the placements the worker may see, above the day opportunities ──

@Composable
fun WorkerPlacementsSection(onOpen: (placementId: Int) -> Unit, viewModel: WorkerPlacementsViewModel = viewModel(key = "worker_placements")) {
    val rules by AppRules.current.collectAsState()
    if (!PlacementsGate.enabled(rules)) return
    val state by viewModel.state.collectAsState()
    LaunchedEffect(Unit) { viewModel.load() }
    val open = state.placements.filter { it.mySeat == null }
    if (open.isEmpty()) return  // nothing to show: the home screen is exactly as before
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("فرص عمل ممتدة", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
        open.forEach { PlacementCard(it) { onOpen(it.id) } }
        HorizontalDivider()
    }
}

// ── «طلباتي» / «مهامي» / «أجوري»: the worker's own placements, apart from the day work ──

/** «طلباتي»: the placements applied to or offered, each opening its screen; accept or decline an offer here. */
@Composable
fun WorkerPlacementApplications(onOpen: (placementId: Int) -> Unit, onOpenSeat: (seatId: Int) -> Unit,
                                viewModel: WorkerPlacementsViewModel = viewModel(key = "worker_placements")) {
    val rules by AppRules.current.collectAsState()
    if (!PlacementsGate.enabled(rules)) return
    val state by viewModel.state.collectAsState()
    LaunchedEffect(Unit) { viewModel.load() }
    val mine = PlacementLogic.mine(state.placements).filter { it.mySeat?.status !in listOf("ACTIVE", "PAUSED_UNPAID", "COMPLETED", "WITHDRAWN", "TERMINATED") }
    if (mine.isEmpty()) return
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("فرص العمل الممتدة", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
        mine.forEach { p ->
            Card(modifier = Modifier.fillMaxWidth()) {
                Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(p.title, style = MaterialTheme.typography.titleMedium)
                    Muted(p.businessName)
                    val seat = p.mySeat
                    when {
                        seat != null && seat.status == "OFFERED" -> {
                            NoteBox("عُرض عليك مقعد. اقبل العرض مرة واحدة أو ارفضه.")
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Button(onClick = { onOpenSeat(seat.id) }, modifier = Modifier.weight(1f)) { Text("راجع الشروط واقبل") }
                            }
                        }
                        seat != null -> Muted("مقعدك: ${seat.statusDisplay}")
                        else -> Muted("طلبك: ${p.myApplication?.statusDisplay.orEmpty()}")
                    }
                    TextButton(onClick = { onOpen(p.id) }) { Text("تفاصيل فرصة العمل الممتدة") }
                }
            }
        }
        HorizontalDivider()
    }
}

/** «مهامي»: the seats whose days run, each opening its calendar; the generated days stay apart from the daily tasks. */
@Composable
fun WorkerPlacementSeats(onOpenSeat: (seatId: Int) -> Unit, viewModel: WorkerPlacementsViewModel = viewModel(key = "worker_placements")) {
    val rules by AppRules.current.collectAsState()
    if (!PlacementsGate.enabled(rules)) return
    val state by viewModel.state.collectAsState()
    LaunchedEffect(Unit) { viewModel.load() }
    val seats = state.seats.filter { it.status in listOf("ACCEPTED", "ACTIVE", "PAUSED_UNPAID") }
    if (seats.isEmpty()) return
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("أيام فرص العمل الممتدة", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
        seats.forEach { s ->
            Card(onClick = { onOpenSeat(s.id) }, modifier = Modifier.fillMaxWidth()) {
                Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text(s.placementTitle, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                        PlacementBadge()
                    }
                    Muted("${s.statusDisplay} · ${s.daysGenerated.toArabic()} يومًا")
                    if (s.status == "PAUSED_UNPAID") NoteBox("المقعد متوقف لتأخر أجر الفترة. افتح المقعد للتفاصيل.", error = true)
                    else Muted("افتح المقعد لتسجيل حضورك وإتمام يومك.")
                }
            }
        }
        HorizontalDivider()
    }
}

/** «أجوري»: the period pays, each on its seat's screen (never day by day). */
@Composable
fun WorkerPeriodPays(onOpenSeat: (seatId: Int) -> Unit, viewModel: WorkerPlacementsViewModel = viewModel(key = "worker_placements")) {
    val rules by AppRules.current.collectAsState()
    if (!PlacementsGate.enabled(rules)) return
    val state by viewModel.state.collectAsState()
    LaunchedEffect(Unit) { viewModel.load() }
    if (state.seats.isEmpty()) return
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("أجور فرص العمل الممتدة", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
        Muted("يُدفع أجر فرصة العمل الممتدة عن الفترة كلها ويُؤكَّد مرة واحدة من صفحة المقعد.")
        state.seats.forEach { s ->
            OutlinedButton(onClick = { onOpenSeat(s.id) }, modifier = Modifier.fillMaxWidth()) { Text("أجور ${s.placementTitle}") }
        }
        HorizontalDivider()
    }
}

// ── one placement, as the worker sees it ──────────────────────────────────────

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PlacementDetailScreen(placementId: Int, onBack: () -> Unit, onOpenSeat: (seatId: Int) -> Unit,
                          viewModel: WorkerPlacementsViewModel = viewModel(key = "worker_placements")) {
    val state by viewModel.state.collectAsState()
    val action by viewModel.action.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var applying by remember { mutableStateOf(false) }
    var coverNote by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(Unit) { viewModel.load() }
    PlacementActionEffect(action, snackbar, { viewModel.resetAction() }) { applying = false }
    val placement = state.placements.firstOrNull { it.id == placementId }
    val busy = action is PlacementAction.Loading

    if (applying && placement != null) {
        AlertDialog(
            onDismissRequest = { applying = false },
            title = { Text("التقدّم لفرصة العمل الممتدة") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("تتقدّم مرة واحدة. إن اختارتك الجهة المستضيفة يصلك عرض مقعد تقبله مرة واحدة، وتُجمَّد شروطه ومحفظة أجرك للمقعد كله.")
                    OutlinedTextField(value = coverNote, onValueChange = { coverNote = it.take(2000) }, label = { Text("كلمة للجهة المستضيفة (اختياري)") }, minLines = 2, modifier = Modifier.fillMaxWidth())
                }
            },
            confirmButton = { Button(onClick = { viewModel.apply(placement.id, coverNote) }, enabled = !busy) { Text("تقدّم") } },
            dismissButton = { TextButton(onClick = { applying = false }) { Text("إلغاء") } }
        )
    }

    Scaffold(
        topBar = { TopAppBar(title = { Text(PLACEMENT_KIND) }, navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع") } }) },
        snackbarHost = { SnackbarHost(snackbar) }
    ) { padding ->
        Refreshable(isRefreshing = false, onRefresh = { viewModel.load() }, modifier = Modifier.padding(padding)) {
            when {
                state.loading -> LoadingIndicator()
                placement == null -> ErrorMessage(message = state.error ?: "فرصة العمل غير موجودة أو غير متاحة.", onRetry = { viewModel.load() })
                else -> Column(modifier = Modifier.fillMaxSize().padding(16.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(placement.title, style = MaterialTheme.typography.headlineSmall)
                    Muted(placement.businessName + (placement.programmeName.takeIf { it.isNotBlank() }?.let { " · ${PlacementLogic.programmeLine(it)}" } ?: ""))
                    PlacementTerms(placement)
                    if (placement.description.isNotBlank()) Text(placement.description, style = MaterialTheme.typography.bodyMedium)
                    Muted("فترة الدفع: ${PlacementsGate.rules().label("pay_period", placement.payPeriod)} · مهلة الدفع ${placement.payGraceDays.toArabic()} أيام بعد نهايتها")
                    HorizontalDivider()
                    val seat = placement.mySeat
                    val app = placement.myApplication
                    when {
                        seat != null -> {
                            NoteBox("مقعدك: ${seat.statusDisplay}")
                            Button(onClick = { onOpenSeat(seat.id) }, modifier = Modifier.fillMaxWidth()) { Text(if (seat.status == "OFFERED") "راجع العرض واقبله" else "افتح مقعدي") }
                        }
                        app != null && app.status == "PENDING" -> {
                            NoteBox("طلبك قيد الانتظار لدى الجهة المستضيفة.")
                            OutlinedButton(onClick = { viewModel.withdrawApplication(placement) }, enabled = !busy, modifier = Modifier.fillMaxWidth(),
                                colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)) { Text("سحب الطلب") }
                        }
                        app != null -> NoteBox("طلبك: ${app.statusDisplay}")
                        placement.status in listOf("PUBLISHED", "RUNNING") -> Button(onClick = { applying = true }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("تقدّم لفرصة العمل الممتدة") }
                        else -> NoteBox("فرصة العمل الممتدة هذه غير متاحة للتقدّم.")
                    }
                }
            }
        }
    }
}

// ── the seat: the calendar, the absences, the period pays, the withdrawal ─────

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SeatScreen(seatId: Int, onBack: () -> Unit, onOpenDay: (assignmentId: String) -> Unit, viewModel: SeatViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val action by viewModel.action.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var withdrawing by remember { mutableStateOf(false) }
    var excusing by remember { mutableStateOf<AbsenceResponse?>(null) }
    var reporting by remember { mutableStateOf<PeriodPayResponse?>(null) }
    val confirm = rememberWageAcknowledgeGate { id, password -> viewModel.confirmPeriod(seatId, id.toInt(), password) }
    LaunchedEffect(seatId) { viewModel.load(seatId) }
    PlacementActionEffect(action, snackbar, { viewModel.resetAction() }) { withdrawing = false; excusing = null; reporting = null }
    val busy = action is PlacementAction.Loading
    val seat = state.seat

    if (withdrawing) ReasonDialog("الانسحاب من المقعد", "يتوقف المقعد فورًا. أيامك المسجَّلة تبقى مستحقة وتُدفع في موعد الفترة. يُبلَّغ الجهة المستضيفة والمؤسسة.",
        "انسحب", isLoading = busy, onDismiss = { withdrawing = false }) { viewModel.withdraw(seatId, it) }
    excusing?.let { a -> ExcuseDialog(isLoading = busy, onDismiss = { excusing = null }) { kind, note -> viewModel.excuse(seatId, a.id, kind, note) } }
    reporting?.let { pp -> ReportPeriodDialog(pp, isLoading = busy, onDismiss = { reporting = null }) { category, description -> viewModel.reportPeriod(seatId, pp.id, category, description) } }

    Scaffold(
        topBar = { TopAppBar(title = { Text("مقعدي في فرصة العمل الممتدة") }, navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع") } }) },
        snackbarHost = { SnackbarHost(snackbar) }
    ) { padding ->
        Refreshable(isRefreshing = false, onRefresh = { viewModel.load(seatId) }, modifier = Modifier.padding(padding)) {
            when {
                state.loading -> LoadingIndicator()
                seat == null -> ErrorMessage(message = state.error ?: "المقعد غير موجود.", onRetry = { viewModel.load(seatId) })
                else -> Column(modifier = Modifier.fillMaxSize().padding(16.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(seat.placementTitle, style = MaterialTheme.typography.headlineSmall)
                    SmallBadge(seat.statusDisplay, periodColor(if (seat.status == "PAUSED_UNPAID") "LATE" else "OPEN"))
                    PlacementLogic.seatMessage(seat, state.periodPays)?.let { NoteBox(it, error = seat.status == "PAUSED_UNPAID") }
                    SeatTerms(seat)
                    if (seat.status == "OFFERED") {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(onClick = { viewModel.acceptSeat(seatId) }, enabled = !busy, modifier = Modifier.weight(1f)) { Text("أقبل المقعد") }
                            OutlinedButton(onClick = { viewModel.declineSeat(seatId) }, enabled = !busy, modifier = Modifier.weight(1f),
                                colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)) { Text("أرفض") }
                        }
                        Muted("القبول مرة واحدة: تُجمَّد الشروط ومحفظة الأجر للمقعد كله.")
                    }
                    state.absences?.terminationRequests?.firstOrNull { it.status == "PENDING" }?.let {
                        NoteBox("طلبت الجهة المستضيفة إنهاء مقعدك بعد غياب متتالٍ بلا عذر، ويقرر فيه مدير البرنامج في المؤسسة. يستمر المقعد حتى القرار.", error = true)
                    }

                    HorizontalDivider()
                    Text("أيام العمل", style = MaterialTheme.typography.titleMedium)
                    if (state.days.isEmpty()) {
                        // no day yet: the first working day, so the screen is not empty before the start
                        if (seat.status in listOf("ACCEPTED", "ACTIVE", "PAUSED_UNPAID", "OFFERED")) Muted(PlacementLogic.firstDayLine(seat))
                        else Muted("لا أيام عمل لهذا المقعد.")
                    } else {
                        Muted("حضر: سجّلت حضورك. أتمّ: ضغطت «أتممت يوم عملي». مسجَّل: أكّدته الجهة المستضيفة ويُدفع مع الفترة. موثّق: أكّدت استلام أجره.")
                        state.days.sortedByDescending { it.workDate }.forEach { day ->
                            SeatDayRow(day, onOpen = { onOpenDay(day.assignmentId) },
                                onExcuse = day.absence?.takeIf { !it.excused }?.let { a -> { excusing = a } })
                        }
                    }

                    if (state.periodPays.isNotEmpty()) {
                        HorizontalDivider()
                        Text("أجور الفترات", style = MaterialTheme.typography.titleMedium)
                        state.periodPays.sortedByDescending { it.periodStart }.forEach { pp ->
                            PeriodPayCard(pp, PeriodViewer.WORKER) {
                                if (pp.awaitsWorker) {
                                    Button(onClick = { confirm(pp.id.toString()) }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("تأكيد استلام الأجر") }
                                    OutlinedButton(onClick = { reporting = pp }, enabled = !busy, modifier = Modifier.fillMaxWidth(),
                                        colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)) { Text("أبلغ عن مشكلة في الأجر") }
                                }
                            }
                        }
                    }

                    if (seat.status in listOf("ACCEPTED", "ACTIVE", "PAUSED_UNPAID")) {
                        HorizontalDivider()
                        OutlinedButton(onClick = { withdrawing = true }, enabled = !busy, modifier = Modifier.fillMaxWidth(),
                            colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)) { Text("الانسحاب من المقعد") }
                    }
                }
            }
        }
    }
}

/** The seat's frozen terms: dates, working days, hours, the daily wage, the pay period with its grace, the wallet. */
@Composable
fun SeatTerms(seat: SeatResponse) {
    val t = seat.termsSnapshot.orEmpty()
    fun s(key: String) = PlacementLogic.seatTerm(seat, key)
    if (t.isNotEmpty()) {
        Muted("من ${formatArabicDate(s("start_date"))} إلى ${formatArabicDate(s("end_date"))}")
        val weekdays = PlacementLogic.seatWeekdays(seat)
        if (weekdays.isNotEmpty()) Muted("أيام العمل: ${PlacementLogic.weekdayNames(weekdays)}")
        if (s("start_time").isNotBlank() && s("end_time").isNotBlank()) Muted("الساعات: ${formatArabicTime(s("start_time"))} إلى ${formatArabicTime(s("end_time"))}")
        val wage = (t["daily_wage"] as? Number)?.toLong()
        if (wage != null) Text("الأجر اليومي: ${wage.toShekels()}", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
        if (s("pay_period").isNotBlank()) {
            val grace = PlacementLogic.seatGraceDays(seat)
            Muted("فترة الدفع: ${PlacementsGate.rules().label("pay_period", s("pay_period"))}" +
                (grace?.let { " · مهلة الدفع ${it.toArabic()} أيام بعد نهايتها" } ?: ""))
        }
        if (seat.payeeWalletLast4.isNotBlank()) Muted("محفظة الأجر المجمّدة: ${"•••• ${seat.payeeWalletLast4}".ltrIsolated()}")
    }
}
