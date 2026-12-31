package com.yawmiyati.app.ui.screens.placements

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.api.QualificationUpdateRequest
import com.yawmiyati.app.data.placements.PlacementsGate
import com.yawmiyati.app.ui.utils.digitsOnly
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.viewmodels.PlacementAction
import com.yawmiyati.app.viewmodels.PlacementLogic
import com.yawmiyati.app.viewmodels.QualificationViewModel

/**
 * «مؤهلي» in the worker's profile (docs/PLACEMENTS.md, section 7): education, speciality, years, syndicate, a reference,
 * and the two consents with their texts. No document upload while the server says documents are off; never a national
 * ID. Shown only while the server's rules say placements are on and the worker has something to show.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun QualificationSection(onMessage: (String) -> Unit, viewModel: QualificationViewModel = viewModel(key = "qualification")) {
    val rules by AppRules.current.collectAsState()
    val hasSomething by PlacementsGate.workerHasSomething.collectAsState()
    if (!PlacementsGate.workerShows(rules, hasSomething)) return
    val state by viewModel.state.collectAsState()
    val action by viewModel.action.collectAsState()
    LaunchedEffect(Unit) { viewModel.load() }
    LaunchedEffect(action) {
        when (val a = action) {
            is PlacementAction.Done -> { onMessage(a.message); viewModel.resetAction() }
            is PlacementAction.Error -> { onMessage(a.message); viewModel.resetAction() }
            else -> {}
        }
    }
    val q = state.qualification ?: return
    var education by remember(q) { mutableStateOf(q.educationLevel) }
    var speciality by remember(q) { mutableStateOf(q.speciality.orEmpty()) }
    var year by remember(q) { mutableStateOf(q.graduationYear?.toString().orEmpty()) }
    var years by remember(q) { mutableStateOf(q.yearsExperience?.toString().orEmpty()) }
    var syndicateName by remember(q) { mutableStateOf(q.syndicateName) }
    var syndicateNumber by remember(q) { mutableStateOf(q.syndicateNumber) }
    var referenceName by remember(q) { mutableStateOf(q.referenceName) }
    var referencePhone by remember(q) { mutableStateOf(q.referencePhone) }
    var consentText by remember { mutableStateOf<Pair<String, String>?>(null) }  // kind to text
    val busy = action is PlacementAction.Loading
    val educationLevels = q.lists["education_level"].orEmpty()
    val specialities = q.lists["speciality"].orEmpty()

    consentText?.let { (kind, text) ->
        // one title and flowing paragraphs: the server's text opens with its own title line and wraps its sentences
        val (title, body) = PlacementLogic.consentParts(if (kind == "DOCUMENT_UPLOAD") "رفع مستند المؤهل" else "الظهور للمؤسسات كمرشَّح", text)
        AlertDialog(
            onDismissRequest = { consentText = null },
            title = { Text(title) },
            text = { Text(body, style = MaterialTheme.typography.bodySmall, modifier = Modifier.verticalScroll(rememberScrollState())) },
            confirmButton = { Button(onClick = { viewModel.consent(kind, true); consentText = null }, enabled = !busy) { Text("أوافق") } },
            dismissButton = { TextButton(onClick = { consentText = null }) { Text("ليس الآن") } }
        )
    }

    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        HorizontalDivider()
        Text("مؤهلي", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
        Muted("يراه أعضاء المؤسسة التي أنت على قائمة برنامجها وفريق وَثْب. لا يُطلب رقم هوية.")
        q.trust?.let { t ->
            val checked = t.documentChecked.size
            Muted("مستوى التوثيق: ${t.labels["DECLARED"] ?: "مصرَّح به"}" +
                (if (checked > 0) " · ${t.labels["DOCUMENT_CHECKED"] ?: "موثّق بمستند"} (${checked.toArabic()})" else "") +
                (if (t.provenByWorkDays > 0) " · ${t.labels["PROVEN_BY_WORK"] ?: "مثبت بالعمل"}: ${t.provenByWorkDays.toArabic()} يومًا" else ""))
        }
        Text("المستوى التعليمي", style = MaterialTheme.typography.labelLarge)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            educationLevels.forEach { o -> FilterChip(selected = education == o.value, onClick = { education = o.value }, label = { Text(o.label) }) }
        }
        if (specialities.isNotEmpty()) {
            Text("التخصص", style = MaterialTheme.typography.labelLarge)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                specialities.forEach { o -> FilterChip(selected = speciality == o.value, onClick = { speciality = if (speciality == o.value) "" else o.value }, label = { Text(o.label) }) }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(value = year, onValueChange = { year = it.digitsOnly().take(4) }, label = { Text("سنة التخرج") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.weight(1f))
            OutlinedTextField(value = years, onValueChange = { years = it.digitsOnly().take(2) }, label = { Text("سنوات الخبرة") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.weight(1f))
        }
        OutlinedTextField(value = syndicateName, onValueChange = { syndicateName = it.take(200) }, label = { Text("النقابة (اختياري)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value = syndicateNumber, onValueChange = { syndicateNumber = it.take(60) }, label = { Text("رقم العضوية (اختياري)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value = referenceName, onValueChange = { referenceName = it.take(200) }, label = { Text("جهة عمل سابقة للمرجعية (اختياري)") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value = referencePhone, onValueChange = { referencePhone = it.take(20) }, label = { Text("هاتف المرجعية (اختياري)") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone), modifier = Modifier.fillMaxWidth())
        // the truth about this number: nobody reads it; it only links the reference to a verified business by its name
        Muted("لا يظهر الرقم للمؤسسات ولا للمنشآت ولا في صفحات المؤهل. يُستخدم فقط لمطابقته برقم منشأة موثّقة في وَثْب، فيظهر اسم المنشأة للمؤسسة بجانب المرجعية.")
        Button(onClick = {
            viewModel.save(QualificationUpdateRequest(
                educationLevel = education, speciality = speciality.ifBlank { null }, graduationYear = year.toIntOrNull(),
                yearsExperience = years.toIntOrNull(), syndicateName = syndicateName.trim(), syndicateNumber = syndicateNumber.trim(),
                referenceName = referenceName.trim(), referencePhone = referencePhone.trim()))
        }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("حفظ المؤهل") }

        // the upload consent is asked only once uploads are on; the line below says why it is not here
        q.consents.filterKeys { it != "DOCUMENT_UPLOAD" || q.documentsEnabled }.forEach { (kind, c) ->
            Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(if (kind == "DOCUMENT_UPLOAD") "رفع مستند المؤهل" else "الظهور للمؤسسات كمرشَّح", style = MaterialTheme.typography.bodyLarge)
                    TextButton(onClick = { consentText = kind to c.text }) { Text("اقرأ نص الموافقة") }
                }
                Switch(checked = c.given, enabled = !busy, onCheckedChange = { on -> if (on) consentText = kind to c.text else viewModel.consent(kind, false) })
            }
        }
        if (!q.documentsEnabled) Muted("رفع المستند غير متاح حاليًا؛ توثيق المؤهل بمستند تسجّله المؤسسة بعد الاطلاع عليه.")
    }
}
