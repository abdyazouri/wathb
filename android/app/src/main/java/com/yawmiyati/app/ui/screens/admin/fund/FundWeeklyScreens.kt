package com.yawmiyati.app.ui.screens.admin.fund

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ViewTimeline
import androidx.compose.material3.Card
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.FundCheckRules
import com.yawmiyati.app.data.admin.FundProgrammeRules
import com.yawmiyati.app.data.admin.FundTone
import com.yawmiyati.app.data.admin.FundWeekLabels
import com.yawmiyati.app.data.admin.ProgrammeFlags
import com.yawmiyati.app.data.api.CheckPreview
import com.yawmiyati.app.data.api.CheckPreviewCategory
import com.yawmiyati.app.data.api.CheckRecord
import com.yawmiyati.app.data.api.FundLine
import com.yawmiyati.app.data.api.FundProgrammeStatus
import com.yawmiyati.app.data.api.FundWeek
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.programmes.DateField
import com.yawmiyati.app.ui.screens.admin.programmes.gazaToday
import com.yawmiyati.app.ui.screens.admin.reserve.DetailLine
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.screens.admin.reserve.SectionHeading
import com.yawmiyati.app.ui.screens.admin.reserve.WakingLoading
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.viewmodels.FundCheckViewModel
import com.yawmiyati.app.viewmodels.FundWeekViewModel
import com.yawmiyati.app.viewmodels.Loadable
import com.yawmiyati.app.viewmodels.ProgrammeDetailViewModel

// ── «فحص الأربعاء» ──

/**
 * «فحص الأربعاء»: the weekly check reserves each chosen programme's quorum from its category pool, activates the
 * programme for the week, and later settles the week and returns the rest.
 */
@Composable
internal fun FundCheckScreen(onBack: () -> Unit, viewModel: FundCheckViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val running by viewModel.running.collectAsState()
    val demoMode by ProgrammeFlags.demoMode.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    ReserveScaffold(
        title = "فحص الأربعاء", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
    ) { data ->
        val p = data.preview
        item { NoteBox(FundCheckRules.intro(p), WathbGoldLight) }
        item { RunSection(p, demoMode, running, viewModel::run) }
        item { SectionHeading("لو جرى الفحص الآن") }
        if (p.categories.isEmpty()) item { NoteBox(FundCheckRules.NOTHING_WAITING, WathbGoldLight) }
        items(p.categories, key = { "preview-${it.category}" }) { PreviewCategoryCard(it) }
        item { SectionHeading("الفحوص السابقة") }
        if (data.history.isEmpty()) item { Muted(FundCheckRules.NO_HISTORY) }
        items(data.history, key = { "check-${it.id}" }) { RecordCard(it) }
    }
}

@Composable
private fun RunSection(p: CheckPreview, demoMode: Boolean, running: Boolean, run: (String?) -> Unit) {
    if (demoMode) {
        var demoWeek by remember { mutableStateOf(FundWeekLabels.saturdayOnOrBefore(gazaToday())) }
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                DateField("الأسبوع", demoWeek, { demoWeek = it })
                Muted(FundCheckRules.demoWeekLine(demoWeek))
                FundButton("تشغيل الفحص الآن", loading = running) {
                    run(FundWeekLabels.saturdayOnOrBefore(demoWeek).toString())
                }
            }
        }
    } else {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            FundButton("تشغيل الفحص", loading = running, enabled = p.canRunNow) { run(null) }
            if (!p.canRunNow) Muted(FundCheckRules.NOT_YET)
        }
    }
}

@Composable
private fun PreviewCategoryCard(c: CheckPreviewCategory) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(c.categoryDisplay, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                Text(FundCheckRules.balanceLine(c), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium,
                    color = MaterialTheme.colorScheme.primary)
            }
            c.waiting.forEach { w ->
                Column(Modifier.padding(vertical = 4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(w.name, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
                        if (w.wouldActivate == true) ToneBadge("يُفعَّل", FundTone.PRIMARY)
                    }
                    Muted(FundCheckRules.waitingLine(w))
                    w.coveragePercent?.let { coverage ->
                        CoverageBar(coverage)
                        Muted(FundCheckRules.coverageLine(coverage))
                    }
                }
            }
            HorizontalDivider()
            DetailLine("يُحجز", c.wouldReserve.display)
            DetailLine("الرصيد بعده", c.balanceAfter.display)
            if (c.note.isNotEmpty()) Muted(c.note)
        }
    }
}

@Composable
private fun RecordCard(r: CheckRecord) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(FundCheckRules.recordTitle(r), Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge,
                    fontWeight = FontWeight.Medium)
                Muted(r.triggerDisplay)
            }
            if (r.categories.isEmpty()) Muted("لا برامج كانت تنتظر.")
            r.categories.forEach { c ->
                Text(FundCheckRules.recordLine(c), style = MaterialTheme.typography.bodySmall)
                Muted(FundCheckRules.activatedLine(c))
            }
        }
    }
}

// ── the fund side of a programme ──

/** «صندوق وَثْب» on a FUND programme's page: its state, quorum for the next week, and its weeks. */
internal fun LazyListScope.fundProgrammeSection(viewModel: ProgrammeDetailViewModel, onOpenWeek: (Int) -> Unit) {
    item(key = "fund") { FundProgrammeSection(viewModel, onOpenWeek) }
}

@Composable
private fun FundProgrammeSection(viewModel: ProgrammeDetailViewModel, onOpenWeek: (Int) -> Unit) {
    val state by viewModel.fund.collectAsState()
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        SectionHeading("صندوق وَثْب")
        when (val s = state) {
            Loadable.Loading -> Column(Modifier.heightIn(max = 160.dp)) { WakingLoading() }
            is Loadable.Failed -> Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
                Text(s.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                TextButton(onClick = viewModel::retryFund) { Text("إعادة المحاولة") }
            }
            is Loadable.Ready -> FundProgrammeContent(s.data, onOpenWeek)
        }
    }
}

@Composable
private fun FundProgrammeContent(s: FundProgrammeStatus, onOpenWeek: (Int) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Row(Modifier.weight(1f)) { ToneBadge(FundProgrammeRules.stateLabel(s), FundProgrammeRules.stateTone(s)) }
        Muted(FundProgrammeRules.waitedLine(s))
    }
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(FundProgrammeRules.quorumTitle(s), style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(s.quorum.display, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.primary)
            Text(FundProgrammeRules.quorumFormula(s), style = MaterialTheme.typography.bodyMedium)
            s.quorumDetails.businesses.forEach { Muted(FundProgrammeRules.businessLine(it)) }
            Muted(FundProgrammeRules.balanceLine(s))
        }
    }
    if (s.weeks.isEmpty()) NoteBox(FundProgrammeRules.NO_WEEKS, WathbGoldLight)
    s.weeks.forEach { w -> WeekRow(w) { onOpenWeek(w.id) } }
}

@Composable
private fun WeekRow(w: FundWeek, onClick: () -> Unit) {
    Card(onClick = onClick, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(FundProgrammeRules.weekTitle(w.weekStart), Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge,
                    fontWeight = FontWeight.Medium)
                ToneBadge(w.statusDisplay, FundProgrammeRules.weekTone(w.status))
            }
            Muted(FundProgrammeRules.weekLine(w))
        }
    }
}

/** A programme week: its numbers, «الدفع اليومي», its statement and, on the demo service, «إقفال الأسبوع الآن». */
@Composable
internal fun FundWeekScreen(weekId: Int, onBack: () -> Unit, onOpen: (FundRoute) -> Unit) {
    val viewModel: FundWeekViewModel = viewModel(key = "fund-week-$weekId") { FundWeekViewModel(weekId) }
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val settling by viewModel.settling.collectAsState()
    val demoMode by ProgrammeFlags.demoMode.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    val week = (state as? Loadable.Ready)?.data
    ReserveScaffold(
        title = week?.let { FundProgrammeRules.weekTitle(it.weekStart) } ?: "أسبوع", onBack = onBack, state = state,
        snackbar = snackbar, message = message, onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
    ) { w ->
        item {
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    DetailLine("الحالة", w.statusDisplay)
                    DetailLine("المحجوز", w.reserved.display)
                    DetailLine("المستحق", w.due.display)
                    DetailLine("المدفوع", w.paid.display)
                    DetailLine("المُعاد للوعاء", w.released.display)
                    if (w.status == "ACTIVE") DetailLine("يُسوّى في", formatArabicDate(w.settlesOn))
                }
            }
        }
        item {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedButton(onClick = { onOpen(FundRoute.Daily(w.programmeId)) }, modifier = Modifier.fillMaxWidth()) {
                    Icon(Icons.Filled.ViewTimeline, contentDescription = null, modifier = Modifier.padding(end = 6.dp))
                    Text("الدفع اليومي")
                }
                Muted(FundProgrammeRules.DAILY_NOTE)
            }
        }
        item { SectionHeading("الكشف") }
        if (w.lines.isEmpty()) item { NoteBox(FundProgrammeRules.NO_LINES, WathbGoldLight) }
        items(w.lines, key = { "line-${it.id}" }) { LineCard(it) }
        if (FundProgrammeRules.showsSettle(w.status, demoMode)) {
            item {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    FundButton("إقفال الأسبوع الآن", loading = settling, color = MaterialTheme.colorScheme.secondary,
                        onClick = viewModel::settle)
                    Muted(FundProgrammeRules.SETTLE_NOTE)
                }
            }
        }
    }
}

@Composable
private fun LineCard(l: FundLine) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(l.business, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Medium)
                Text(l.amountDue.display, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold,
                    color = MaterialTheme.colorScheme.primary)
            }
            Muted(FundProgrammeRules.daysLine(l))
            FundProgrammeRules.paymentLine(l)?.let { Muted(it) }
        }
    }
}
