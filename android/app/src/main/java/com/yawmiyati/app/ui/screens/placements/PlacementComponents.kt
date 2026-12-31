package com.yawmiyati.app.ui.screens.placements

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.selectable
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.data.api.PeriodPayResponse
import com.yawmiyati.app.data.api.PlacementResponse
import com.yawmiyati.app.data.api.SeatDayResponse
import com.yawmiyati.app.data.placements.PlacementsGate
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.formatArabicTime
import com.yawmiyati.app.ui.utils.isoDate
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toShekels
import com.yawmiyati.app.ui.utils.toWholeShekels
import com.yawmiyati.app.viewmodels.PeriodViewer
import com.yawmiyati.app.viewmodels.PlacementLogic
import java.time.Instant
import java.time.ZoneOffset

/** The shared pieces of «فرص العمل الممتدة»: cards, badges and the small dialogs, same words as iOS. */

val PLACEMENT_KIND = "فرصة عمل ممتدة"

@Composable
fun PlacementBadge(modifier: Modifier = Modifier) {
    Surface(color = MaterialTheme.colorScheme.secondaryContainer, shape = MaterialTheme.shapes.small, modifier = modifier) {
        Text(PLACEMENT_KIND, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSecondaryContainer,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp))
    }
}

@Composable
fun SmallBadge(text: String, color: Color) {
    Surface(color = color.copy(alpha = 0.12f), shape = MaterialTheme.shapes.small) {
        Text(text, style = MaterialTheme.typography.labelSmall, color = color, modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp))
    }
}

@Composable
fun Muted(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
fun NoteBox(text: String, error: Boolean = false) {
    Surface(
        color = if (error) MaterialTheme.colorScheme.errorContainer else MaterialTheme.colorScheme.secondaryContainer,
        shape = MaterialTheme.shapes.small, modifier = Modifier.fillMaxWidth()
    ) {
        Text(text, style = MaterialTheme.typography.bodySmall,
            color = if (error) MaterialTheme.colorScheme.onErrorContainer else MaterialTheme.colorScheme.onSecondaryContainer,
            modifier = Modifier.padding(8.dp))
    }
}

/** The worker's card: dates, hours, daily wage and the monthly estimate, labelled as the server labels it. */
@Composable
fun PlacementCard(placement: PlacementResponse, onClick: () -> Unit) {
    Card(onClick = onClick, modifier = Modifier.fillMaxWidth(), elevation = CardDefaults.cardElevation(defaultElevation = 2.dp)) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.Top) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(placement.title, style = MaterialTheme.typography.titleMedium)
                    Muted(placement.businessName)
                }
                PlacementBadge()
            }
            PlacementTerms(placement)
            placement.mySeat?.let { SmallBadge("مقعدك: ${it.statusDisplay}", MaterialTheme.colorScheme.primary) }
                ?: placement.myApplication?.let { SmallBadge("طلبك: ${it.statusDisplay}", MaterialTheme.colorScheme.secondary) }
        }
    }
}

@Composable
fun PlacementTerms(p: PlacementResponse) {
    Text("من ${formatArabicDate(p.startDate)} إلى ${formatArabicDate(p.endDate)}", style = MaterialTheme.typography.bodyMedium)
    Muted("أيام العمل: ${PlacementLogic.weekdayNames(p.workingWeekdays)}")
    Muted("الساعات: ${formatArabicTime(p.startTime)} إلى ${formatArabicTime(p.endTime)}")
    Text("الأجر اليومي: ${p.dailyWage.toShekels()}", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
    // a whole number of shekels on one short line: the estimate is for information only
    p.monthlyEstimate?.let { Muted("تقدير شهري للاطلاع: ${it.amount.toWholeShekels()}") }
    if (p.locationCity.isNotBlank()) Muted("الموقع: ${p.locationCity}${if (p.locationAddress.isNotBlank()) "، ${p.locationAddress}" else ""}")
    Muted("المقاعد: ${p.seatsHeld.toArabic()} / ${p.seatCount.toArabic()} · ${p.statusDisplay}")
}

fun dayStateColor(state: String): Color = when (state) {
    "VERIFIED" -> Color(0xFF2E7D32)
    "RECORDED" -> Color(0xFF00695C)
    "ATTENDED", "DONE" -> Color(0xFF1565C0)
    "ABSENT" -> Color(0xFFC62828)
    "EXCUSED" -> Color(0xFFEF6C00)
    else -> Color(0xFF616161)
}

/** One day of the seat's calendar, with its state («حضر», «غائب», «مسجَّل», «موثّق»). */
@Composable
fun SeatDayRow(day: SeatDayResponse, onOpen: (() -> Unit)?, onExcuse: (() -> Unit)? = null) {
    Row(modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
        Column(modifier = Modifier.weight(1f)) {
            Text(formatArabicDate(day.workDate), style = MaterialTheme.typography.bodyMedium)
            day.absence?.takeIf { it.excused }?.let { Muted("العذر: ${it.excuseKindDisplay}${if (it.excuseNote.isNotBlank()) " (${it.excuseNote})" else ""}") }
        }
        SmallBadge(day.stateDisplay.ifBlank { day.state }, dayStateColor(day.state))
        if (day.state == "ABSENT" && onExcuse != null) TextButton(onClick = onExcuse) { Text("أضف عذرًا") }
        else if (onOpen != null && day.state in listOf("UPCOMING", "ATTENDED", "DONE")) TextButton(onClick = onOpen) { Text("افتح اليوم") }
    }
}

fun periodColor(status: String): Color = when (status) {
    "VERIFIED" -> Color(0xFF2E7D32)
    "LATE", "DISPUTED" -> Color(0xFFC62828)
    "AWAITING_ACK", "DECLARED" -> Color(0xFF1565C0)
    "DUE" -> Color(0xFFEF6C00)
    else -> Color(0xFF616161)
}

/**
 * The period's amount with its state, told in the viewer's words (the host never reads the worker's «أكّد الاستلام»);
 * the actions come from the caller (one confirmation, one report, or the transfer).
 */
@Composable
fun PeriodPayCard(pay: PeriodPayResponse, viewer: PeriodViewer = PeriodViewer.WORKER, actions: @Composable () -> Unit = {}) {
    Card(modifier = Modifier.fillMaxWidth(), elevation = CardDefaults.cardElevation(defaultElevation = 1.dp)) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text("أجر الفترة ${pay.periodDisplay}", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                SmallBadge(pay.statusDisplay.ifBlank { pay.status }, periodColor(pay.status))
            }
            Text(pay.totalAmount.toShekels(), style = MaterialTheme.typography.headlineSmall, color = MaterialTheme.colorScheme.primary)
            Muted("${pay.daysCount.toArabic()} يوم عمل مسجَّل · موعد الدفع ${formatArabicDate(pay.effectiveDueDate)}")
            PlacementLogic.periodMessage(pay, viewer)?.let { NoteBox(it, error = pay.isLate) }
            PlacementLogic.extensionMessage(pay)?.let { Muted(it) }
            actions()
        }
    }
}

/** A short free-text reason: withdrawal, termination request, cancellation. */
@Composable
fun ReasonDialog(title: String, body: String, confirmLabel: String, required: Boolean = true, isLoading: Boolean,
                 onDismiss: () -> Unit, onConfirm: (String) -> Unit) {
    var reason by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(body, style = MaterialTheme.typography.bodyMedium)
                OutlinedTextField(value = reason, onValueChange = { reason = it.take(500) },
                    label = { Text(if (required) "السبب (مطلوب)" else "السبب (اختياري)") }, minLines = 2, modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = {
            Button(onClick = { onConfirm(reason.trim()) }, enabled = !isLoading && (!required || reason.isNotBlank()),
                colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error)) { Text(confirmLabel) }
        },
        dismissButton = { TextButton(onClick = onDismiss, enabled = !isLoading) { Text("إلغاء") } }
    )
}

/** The worker's one excuse for an absent day: a kind from the server's list and a short note. */
@Composable
fun ExcuseDialog(isLoading: Boolean, onDismiss: () -> Unit, onConfirm: (kind: String, note: String) -> Unit) {
    val kinds = PlacementsGate.rules().options("excuse_kind")
    var kind by rememberSaveable { mutableStateOf(kinds.firstOrNull()?.first.orEmpty()) }
    var note by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("عذر عن يوم الغياب") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("تراه المنشأة والمؤسسة. اليوم بعذر لا يُحسب في حد الإنهاء.", style = MaterialTheme.typography.bodySmall)
                kinds.forEach { (value, label) ->
                    Row(modifier = Modifier.fillMaxWidth().selectable(selected = kind == value, onClick = { kind = value }),
                        verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(selected = kind == value, onClick = { kind = value })
                        Text(label)
                    }
                }
                OutlinedTextField(value = note, onValueChange = { note = it.take(300) }, label = { Text("ملاحظة قصيرة (اختياري)") },
                    modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = { Button(onClick = { onConfirm(kind, note.trim()) }, enabled = !isLoading && kind.isNotBlank()) { Text("إضافة العذر") } },
        dismissButton = { TextButton(onClick = onDismiss, enabled = !isLoading) { Text("إلغاء") } }
    )
}

/** «أبلغ عن مشكلة في الأجر»: short or not arrived, for the whole period (never a part of it). */
@Composable
fun ReportPeriodDialog(pay: PeriodPayResponse, isLoading: Boolean, onDismiss: () -> Unit, onConfirm: (category: String, description: String) -> Unit) {
    var category by rememberSaveable { mutableStateOf("PAYMENT_NOT_RECEIVED") }
    var description by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("أبلغ عن مشكلة في الأجر") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("أجر الفترة ${pay.periodDisplay}: ${pay.totalAmount.toShekels()}. يُحسم البلاغ عن أيام الفترة كلها لدى مشرف وَثْب.",
                    style = MaterialTheme.typography.bodySmall)
                listOf("PAYMENT_NOT_RECEIVED" to "لم يصل الأجر", "WAGE_DISPUTED" to "وصل ناقصًا").forEach { (value, label) ->
                    Row(modifier = Modifier.fillMaxWidth().selectable(selected = category == value, onClick = { category = value }),
                        verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(selected = category == value, onClick = { category = value })
                        Text(label)
                    }
                }
                OutlinedTextField(value = description, onValueChange = { description = it.take(2000) }, label = { Text("وصف المشكلة (اختياري)") },
                    minLines = 2, modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = {
            Button(onClick = { onConfirm(category, description.trim()) }, enabled = !isLoading,
                colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error)) { Text("إرسال البلاغ") }
        },
        dismissButton = { TextButton(onClick = onDismiss, enabled = !isLoading) { Text("إلغاء") } }
    )
}

/** The host asks to pay later: a reason from the fixed list and a date within the server's maximum. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ExtensionRequestDialog(pay: PeriodPayResponse, isLoading: Boolean, onDismiss: () -> Unit,
                           onConfirm: (reasonKind: String, until: String, note: String) -> Unit) {
    val rules = PlacementsGate.rules()
    val reasons = rules.options("extension_reason")
    val maxDays = rules.maxExtensionDays
    var reason by rememberSaveable { mutableStateOf(reasons.firstOrNull()?.first.orEmpty()) }
    var until by rememberSaveable { mutableStateOf("") }
    var note by rememberSaveable { mutableStateOf("") }
    var showPicker by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val pickerState = rememberDatePickerState()
    if (showPicker) {
        DatePickerDialog(
            onDismissRequest = { showPicker = false },
            confirmButton = {
                TextButton(onClick = {
                    pickerState.selectedDateMillis?.let { millis ->
                        val d = Instant.ofEpochMilli(millis).atZone(ZoneOffset.UTC).toLocalDate()
                        until = isoDate(d.year, d.monthValue, d.dayOfMonth)
                    }
                    showPicker = false
                }) { Text("موافق") }
            },
            dismissButton = { TextButton(onClick = { showPicker = false }) { Text("إلغاء") } }
        ) { DatePicker(state = pickerState) }
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("طلب تمديد موعد الدفع") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("موعد الدفع الحالي ${formatArabicDate(pay.effectiveDueDate)}. أقصى تمديد ${maxDays.toArabic()} يومًا. السبب التقني يقرر فيه مشرف وَثْب، وما سواه مدير البرنامج في المؤسسة. يُبلَّغ العامل بالطلب وبالقرار.",
                    style = MaterialTheme.typography.bodySmall)
                reasons.forEach { (value, label) ->
                    Row(modifier = Modifier.fillMaxWidth().selectable(selected = reason == value, onClick = { reason = value }),
                        verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(selected = reason == value, onClick = { reason = value })
                        Text(label, style = MaterialTheme.typography.bodyMedium)
                    }
                }
                OutlinedButton(onClick = { showPicker = true }, modifier = Modifier.fillMaxWidth()) {
                    Text(if (until.isBlank()) "اختر التاريخ المطلوب" else "حتى ${formatArabicDate(until)}")
                }
                OutlinedTextField(value = note, onValueChange = { note = it.take(500) }, label = { Text("ملاحظة (اختياري)") }, modifier = Modifier.fillMaxWidth())
                error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            }
        },
        confirmButton = {
            Button(onClick = {
                val problem = PlacementLogic.extensionDateError(until, pay.effectiveDueDate, maxDays)
                if (problem != null) error = problem else onConfirm(reason, until, note.trim())
            }, enabled = !isLoading && reason.isNotBlank()) { Text("إرسال الطلب") }
        },
        dismissButton = { TextButton(onClick = onDismiss, enabled = !isLoading) { Text("إلغاء") } }
    )
}

/** The admin settles a disputed period as one day is settled today: «الدفع تم» or «الدفع لم يتم», with a note. */
@Composable
fun PeriodSettleDialog(pay: PeriodPayResponse, action: String, isLoading: Boolean, onDismiss: () -> Unit, onConfirm: (notes: String) -> Unit) {
    var notes by rememberSaveable { mutableStateOf("") }
    val verify = action == "verify"
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (verify) "تأكيد: الدفع تم (عن الفترة كلها)" else "تأكيد: الدفع لم يتم (عن الفترة كلها)") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("أجر الفترة ${pay.periodDisplay}: ${pay.totalAmount.toShekels()} عن ${pay.daysCount.toArabic()} يومًا.",
                    style = MaterialTheme.typography.bodyMedium)
                Text(if (verify) "تُسجَّل أيام الفترة كلها مدفوعة وتُغلق نزاعاتها." else "تعود أيام الفترة مستحقة، وعلى الجهة المستضيفة أن تدفع وتسجّل الدفع من جديد.",
                    style = MaterialTheme.typography.bodySmall)
                OutlinedTextField(value = notes, onValueChange = { notes = it }, label = { Text("ملاحظات المراجعة (مطلوبة)") }, minLines = 2, modifier = Modifier.fillMaxWidth())
                Muted("لا تكتب اسمًا أو رقم هاتف في الملاحظة")
            }
        },
        confirmButton = { Button(onClick = { onConfirm(notes.trim()) }, enabled = !isLoading && notes.isNotBlank()) { Text("تأكيد") } },
        dismissButton = { TextButton(onClick = onDismiss, enabled = !isLoading) { Text("إلغاء") } }
    )
}
