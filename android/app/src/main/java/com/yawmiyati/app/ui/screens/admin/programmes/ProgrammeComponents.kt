package com.yawmiyati.app.ui.screens.admin.programmes

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountBalance
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.BarChart
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material3.Card
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SelectableDates
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.admin.ProgrammeLabels
import com.yawmiyati.app.data.api.ProgrammeInfo
import com.yawmiyati.app.ui.components.ArabicDigitsPicker
import com.yawmiyati.app.ui.screens.admin.AdminBackBar
import com.yawmiyati.app.ui.screens.admin.AdminBadge
import com.yawmiyati.app.ui.screens.admin.AdminToolRow
import com.yawmiyati.app.ui.screens.admin.fund.FundRoute
import com.yawmiyati.app.ui.screens.admin.fund.FundRouteScreen
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.theme.WathbGoldDark
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toArabic
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZoneOffset

/** The screens of «المؤسسات والبرامج», opened above the tabs (iOS pushes them; its sheets are full screens here). */
sealed interface ProgrammesRoute {
    data object Hub : ProgrammesRoute
    data object Institutions : ProgrammesRoute
    data class Institution(val id: Int, val name: String) : ProgrammesRoute
    data object Programmes : ProgrammesRoute
    data class Programme(val id: Int, val name: String) : ProgrammesRoute
    /** «برنامج جديد»: a fresh form each time it opens. */
    data class NewProgramme(val nonce: Long = System.nanoTime()) : ProgrammesRoute
    data class EditProgramme(val programme: ProgrammeInfo) : ProgrammesRoute
    data class AddBusinesses(val programmeId: Int, val operatingDays: Int) : ProgrammesRoute
    /** A screen of «صندوق وَثْب» opened from a programme (a fund week, «الدفع اليومي لهذا البرنامج»). */
    data class Fund(val route: FundRoute) : ProgrammesRoute
}

/** The screen of one [ProgrammesRoute]; [onDone] goes back and shows its message. */
@Composable
fun ProgrammesRouteScreen(
    route: ProgrammesRoute,
    onBack: () -> Unit,
    onOpen: (ProgrammesRoute) -> Unit,
    onDone: (String) -> Unit,
) = when (route) {
    ProgrammesRoute.Hub -> InstitutionsProgrammesHub(onBack, onOpen)
    ProgrammesRoute.Institutions -> InstitutionsScreen(onBack, onOpen)
    is ProgrammesRoute.Institution -> InstitutionDetailScreen(route.id, route.name, onBack, onOpen)
    ProgrammesRoute.Programmes -> ProgrammesScreen(onBack, onOpen)
    is ProgrammesRoute.Programme -> ProgrammeDetailScreen(route.id, route.name, onBack, onOpen)
    is ProgrammesRoute.NewProgramme -> ProgrammeWizardScreen(route.nonce, onBack, onDone)
    is ProgrammesRoute.EditProgramme -> ProgrammeEditScreen(route.programme, onBack, onDone)
    is ProgrammesRoute.AddBusinesses -> AddBusinessesScreen(route.programmeId, route.operatingDays, onBack, onDone)
    is ProgrammesRoute.Fund -> FundRouteScreen(route.route, onBack, { onOpen(ProgrammesRoute.Fund(it)) }, onDone)
}

/**
 * «المؤسسات والبرامج»: the admin creates institutions, their members and simple programmes, and delegates each
 * programme to an institution.
 */
@Composable
private fun InstitutionsProgrammesHub(onBack: () -> Unit, onOpen: (ProgrammesRoute) -> Unit) {
    LaunchedEffect(Unit) { AppRules.refresh() }  // the sectors, kinds and roles the server decides
    Scaffold(topBar = { AdminBackBar("المؤسسات والبرامج", onBack) }) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            item { Spacer(Modifier.height(6.dp)) }
            item {
                AdminToolRow("المؤسسات", "الجهات وأعضاؤها، وروابط الدخول", Icons.Filled.AccountBalance) {
                    onOpen(ProgrammesRoute.Institutions)
                }
            }
            item {
                AdminToolRow("البرامج", "إنشاء برنامج بسيط وتفويضه لمؤسسة، والمنشآت والملخّص", Icons.Filled.BarChart) {
                    onOpen(ProgrammesRoute.Programmes)
                }
            }
        }
    }
}

@Composable
internal fun stageColor(stage: String): Color = when (stage) {
    "RUNNING" -> MaterialTheme.colorScheme.primary
    "ENDED" -> MaterialTheme.colorScheme.onSurfaceVariant
    "CANCELLED" -> MaterialTheme.colorScheme.error
    else -> WathbGoldDark
}

@Composable
internal fun StageBadge(stage: String) = AdminBadge(ProgrammeLabels.stage(stage), stageColor(stage))

/** «البناء · من ١ يناير ٢٠٢٧ إلى ٢٨ يناير ٢٠٢٧»: start first whatever the bidi run, and no category when there is none. */
internal fun programmeSpan(p: ProgrammeInfo): String {
    val dates = "من ${formatArabicDate(p.startDate)} إلى ${formatArabicDate(p.endDate)}"
    val category = if (p.category.isBlank() && p.categoryDisplay.isBlank()) "" else ProgrammeLabels.category(p.category, p.categoryDisplay)
    return if (category.isBlank()) dates else "$category · $dates"
}

/** A programme in a list: name, stage, institution, category and dates. */
@Composable
internal fun ProgrammeRow(p: ProgrammeInfo, onClick: () -> Unit) {
    Card(onClick = onClick, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.Top) {
                Text(p.name, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
                StageBadge(p.stage)
            }
            Text(p.institution.name, style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            Muted(programmeSpan(p))
        }
    }
}

/** The message under a field the check refused. */
@Composable
internal fun FieldError(text: String?) {
    if (text != null) Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
}

/** A day picked on the calendar («تاريخ البداية: ١ يناير ٢٠٢٧»); [max] limits it (no later day). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun DateField(
    label: String,
    date: LocalDate,
    onPick: (LocalDate) -> Unit,
    enabled: Boolean = true,
    max: LocalDate? = null,
) {
    var picking by remember { mutableStateOf(false) }
    OutlinedButton(onClick = { picking = true }, enabled = enabled, modifier = Modifier.fillMaxWidth()) {
        Text("$label: ${formatArabicDate(date.toString())}")
    }
    if (picking) {
        // The calendar's days are UTC midnights.
        val state = rememberDatePickerState(
            initialSelectedDateMillis = date.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli(),
            selectableDates = object : SelectableDates {
                override fun isSelectableDate(utcTimeMillis: Long) =
                    max == null || !Instant.ofEpochMilli(utcTimeMillis).atZone(ZoneOffset.UTC).toLocalDate().isAfter(max)
                override fun isSelectableYear(year: Int) = max == null || year <= max.year
            }
        )
        DatePickerDialog(
            onDismissRequest = { picking = false },
            confirmButton = {
                TextButton(onClick = {
                    state.selectedDateMillis?.let { onPick(Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate()) }
                    picking = false
                }) { Text("تأكيد") }
            },
            dismissButton = { TextButton(onClick = { picking = false }) { Text("إلغاء") } }
        ) {
            ArabicDigitsPicker { DatePicker(state = state, showModeToggle = false) }
        }
    }
}

/** «أيام التشغيل في الأسبوع: ٦» with − and + (1 to 7). */
@Composable
internal fun OperatingDaysStepper(value: Int, onChange: (Int) -> Unit, enabled: Boolean = true) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text("أيام التشغيل في الأسبوع: ${value.toArabic()}", Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge,
            color = if (enabled) Color.Unspecified else MaterialTheme.colorScheme.onSurfaceVariant)
        IconButton(onClick = { onChange(value - 1) }, enabled = enabled && value > 1) {
            Icon(Icons.Filled.Remove, contentDescription = "أقل")
        }
        IconButton(onClick = { onChange(value + 1) }, enabled = enabled && value < 7) {
            Icon(Icons.Filled.Add, contentDescription = "أكثر")
        }
    }
}

/** Today in Gaza (the server's days). */
internal fun gazaToday(): LocalDate = LocalDate.now(ZoneId.of("Asia/Gaza"))
