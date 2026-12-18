package com.yawmiyati.app.ui.screens.admin.programmes

import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Link
import androidx.compose.material.icons.filled.PersonAdd
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.ProgrammeLabels
import com.yawmiyati.app.data.api.InstitutionMember
import com.yawmiyati.app.data.api.InstitutionRow
import com.yawmiyati.app.data.api.MemberLink
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.screens.admin.AdminBadge
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.reserve.EmptyLine
import com.yawmiyati.app.ui.screens.admin.reserve.MenuField
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.screens.admin.reserve.SectionHeading
import com.yawmiyati.app.ui.theme.WathbGoldDark
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.viewmodels.InstitutionDetailViewModel
import com.yawmiyati.app.viewmodels.InstitutionsViewModel
import kotlinx.coroutines.launch

/** «المؤسسات»: the institutions (name, kind, number of programmes) and «مؤسسة جديدة». */
@Composable
internal fun InstitutionsScreen(
    onBack: () -> Unit,
    onOpen: (ProgrammesRoute) -> Unit,
    viewModel: InstitutionsViewModel = viewModel(),
) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var creating by remember { mutableStateOf(false) }

    ReserveScaffold(
        title = "المؤسسات", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
        actions = {
            TextButton(onClick = { creating = true }) {
                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                Text("مؤسسة جديدة")
            }
        }
    ) { rows ->
        if (rows.isEmpty()) item { EmptyLine("لا مؤسسات بعد. أنشئ أول مؤسسة.") }
        items(rows, key = { it.id }) { row -> InstitutionCard(row) { onOpen(ProgrammesRoute.Institution(row.id, row.name)) } }
    }

    if (creating) NewInstitutionDialog(onDismiss = { creating = false }) { name, kind -> viewModel.create(name, kind) }
}

@Composable
private fun InstitutionCard(row: InstitutionRow, onClick: () -> Unit) {
    Card(onClick = onClick, modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.padding(14.dp), verticalAlignment = Alignment.Top) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(row.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
                Muted(ProgrammeLabels.kind(row.kind))
            }
            Muted("البرامج: ${(row.programmesCount ?: 0).toArabic()}")
        }
    }
}

/** «مؤسسة جديدة»: name and kind. */
@Composable
private fun NewInstitutionDialog(onDismiss: () -> Unit, onCreate: suspend (String, String) -> String?) {
    var name by remember { mutableStateOf("") }
    var kind by remember { mutableStateOf("ASSOCIATION") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text("مؤسسة جديدة") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("اسم المؤسسة") },
                    singleLine = true, modifier = Modifier.fillMaxWidth())
                MenuField("النوع", kind, ProgrammeLabels.kinds, { kind = it })
                if (kind == "WATHB_FUND") NoteBox("برامج صندوق وَثْب مسار تمويلها «صندوق وَثْب» دائمًا.", WathbGoldLight)
                FieldError(error)
            }
        },
        confirmButton = {
            TextButton(
                enabled = !busy && name.isNotBlank(),
                onClick = {
                    busy = true
                    error = null
                    scope.launch {
                        val failure = onCreate(name, kind)
                        busy = false
                        if (failure == null) onDismiss() else error = failure
                    }
                }
            ) { if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("إنشاء المؤسسة") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("إلغاء") } }
    )
}

/** An institution: its members (with «عضو جديد» and «رابط جديد») and its programmes. */
@Composable
internal fun InstitutionDetailScreen(id: Int, name: String, onBack: () -> Unit, onOpen: (ProgrammesRoute) -> Unit) {
    val viewModel: InstitutionDetailViewModel = viewModel(key = "institution-$id") { InstitutionDetailViewModel(id) }
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var addingMember by remember { mutableStateOf(false) }
    var renewing by remember { mutableStateOf<InstitutionMember?>(null) }
    var renewBusy by remember { mutableStateOf<Int?>(null) }
    // The one-time link on screen: kept only while its dialog is open (never saved).
    var link by remember { mutableStateOf<MemberLink?>(null) }
    val scope = rememberCoroutineScope()
    val title = (state as? com.yawmiyati.app.viewmodels.Loadable.Ready)?.data?.name ?: name

    ReserveScaffold(
        title = title, onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load
    ) { detail ->
        item { Muted(ProgrammeLabels.kind(detail.kind)) }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Row(Modifier.weight(1f)) { SectionHeading("الأعضاء") }
                TextButton(onClick = { addingMember = true }) {
                    Icon(Icons.Filled.PersonAdd, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                    Text("عضو جديد")
                }
            }
        }
        if (detail.members.isEmpty()) item { NoteBox("لا أعضاء بعد.", WathbGoldLight) }
        items(detail.members, key = { "member-${it.id}" }) { m ->
            MemberCard(m, busy = renewBusy == m.id, enabled = renewBusy == null) { renewing = m }
        }
        item { SectionHeading("البرامج") }
        if (detail.programmes.isEmpty()) {
            item { NoteBox("لا برامج لهذه المؤسسة بعد. أنشئ برنامجًا من «البرامج».", WathbGoldLight) }
        }
        items(detail.programmes, key = { "programme-${it.id}" }) { p ->
            ProgrammeRow(p) { onOpen(ProgrammesRoute.Programme(p.id, p.name)) }
        }
    }

    if (addingMember) {
        NewMemberDialog(onDismiss = { addingMember = false }) { memberName, email, role ->
            val (created, error) = viewModel.createMember(memberName, email, role)
            if (created != null) link = created  // shown once the form has closed
            error
        }
    }
    renewing?.let { m ->
        AlertDialog(
            onDismissRequest = { renewing = null },
            title = { Text("رابط جديد") },
            text = { Text("رابط جديد لتعيين كلمة مرور «${m.name}». الرابط الجديد يُبطل السابق.") },
            confirmButton = {
                TextButton(onClick = {
                    renewing = null
                    renewBusy = m.id
                    scope.launch {
                        viewModel.newLink(m)?.let { link = it }
                        renewBusy = null
                    }
                }) { Text("إصدار رابط جديد") }
            },
            dismissButton = { TextButton(onClick = { renewing = null }) { Text("تراجع") } }
        )
    }
    if (!addingMember) link?.let { MemberLinkDialog(it) { link = null } }
}

@Composable
private fun MemberCard(m: InstitutionMember, busy: Boolean, enabled: Boolean, onRenew: () -> Unit) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.Top) {
                Text(m.name, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
                AdminBadge(ProgrammeLabels.role(m.role), MaterialTheme.colorScheme.primary)
            }
            Text(m.email, style = MaterialTheme.typography.bodyMedium.copy(textDirection = TextDirection.Ltr),
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (!m.hasPassword) Muted("لم يعيّن كلمة المرور بعد", color = WathbGoldDark)
            TextButton(onClick = onRenew, enabled = enabled) {
                if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                else {
                    Icon(Icons.Filled.Link, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                    Text("رابط جديد")
                }
            }
            Muted("الرابط الجديد يُبطل السابق.")
        }
    }
}

/** «عضو جديد»: name, email and role. The member's one-time link follows. */
@Composable
private fun NewMemberDialog(onDismiss: () -> Unit, onCreate: suspend (String, String, String) -> String?) {
    var name by remember { mutableStateOf("") }
    var email by remember { mutableStateOf("") }
    var role by remember { mutableStateOf("MANAGER") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text("عضو جديد") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("الاسم") },
                    singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(
                    value = email, onValueChange = { email = it }, label = { Text("البريد الإلكتروني") },
                    singleLine = true, textStyle = latinFieldTextStyle(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email), modifier = Modifier.fillMaxWidth()
                )
                Text("الدور", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    ProgrammeLabels.roles.forEach { (value, label) ->
                        FilterChip(selected = role == value, onClick = { role = value }, label = { Text(label) })
                    }
                }
                FieldError(error)
            }
        },
        confirmButton = {
            TextButton(
                enabled = !busy && name.isNotBlank() && "@" in email,
                onClick = {
                    busy = true
                    error = null
                    scope.launch {
                        val failure = onCreate(name, email, role)
                        busy = false
                        if (failure == null) onDismiss() else error = failure
                    }
                }
            ) { if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("إضافة العضو") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("إلغاء") } }
    )
}

/** The one-time link, shown once with a share button. Nothing keeps it after this dialog closes. */
@Composable
private fun MemberLinkDialog(link: MemberLink, onDone: () -> Unit) {
    val context = LocalContext.current
    AlertDialog(
        onDismissRequest = {},  // closed only with «تم»
        properties = DialogProperties(dismissOnBackPress = false, dismissOnClickOutside = false),
        title = { Text("رابط لمرة واحدة") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("رابط تعيين كلمة المرور لـ«${link.member.name}»", style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Medium)
                SelectionContainer {
                    Text(
                        link.setPasswordLink,
                        style = MaterialTheme.typography.bodyMedium.copy(
                            fontFamily = FontFamily.Monospace, textDirection = TextDirection.Ltr
                        ),
                        modifier = Modifier.fillMaxWidth()
                            .background(MaterialTheme.colorScheme.surfaceVariant, RoundedCornerShape(12.dp))
                            .padding(12.dp)
                    )
                }
                NoteBox("أرسل الرابط لصاحبه فقط. صالح ${link.linkValidHours.toArabic()} ساعة.", WathbGoldLight)
                Button(
                    onClick = {
                        val send = Intent(Intent.ACTION_SEND).apply {
                            type = "text/plain"
                            putExtra(Intent.EXTRA_TEXT, link.setPasswordLink)
                        }
                        context.startActivity(Intent.createChooser(send, "مشاركة الرابط"))
                    },
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Icon(Icons.Filled.Share, contentDescription = null, modifier = Modifier.padding(end = 6.dp))
                    Text("مشاركة الرابط")
                }
                Muted("لن يظهر هذا الرابط مرة أخرى. إن ضاع، أصدر «رابط جديد».")
            }
        },
        confirmButton = { TextButton(onClick = onDone) { Text("تم") } }
    )
}
