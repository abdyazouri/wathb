package com.yawmiyati.app.ui.screens.admin.tools

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.CategoryRules
import com.yawmiyati.app.data.api.CategoryBody
import com.yawmiyati.app.data.api.CategoryRow
import com.yawmiyati.app.ui.components.ArabicDigitsTransformation
import com.yawmiyati.app.ui.screens.admin.AdminBadge
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.programmes.FieldError
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.utils.digitsOnly
import com.yawmiyati.app.viewmodels.AdminCategoriesViewModel
import kotlinx.coroutines.launch

/**
 * «القطاعات»: the sectors of work opportunities (backend jobs/admin_categories.py). A stopped sector leaves every new
 * choice and old records keep showing it; only a sector nothing uses can be deleted. Every change is in the audit log.
 */
@Composable
fun CategoriesScreen(onBack: () -> Unit, viewModel: AdminCategoriesViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var form by remember { mutableStateOf<FormTarget?>(null) }
    var deleting by remember { mutableStateOf<CategoryRow?>(null) }

    ReserveScaffold(
        title = "القطاعات", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
        actions = {
            TextButton(onClick = { form = FormTarget(null) }) {
                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.padding(end = 4.dp))
                Text(CategoryRules.NEW_TITLE)
            }
        },
        header = { item { NoteBox(CategoryRules.NOTE, WathbGoldLight) } }
    ) { rows ->
        items(rows, key = { "category-${it.id}" }) { c ->
            CategoryCard(c, onEdit = { form = FormTarget(c) }, onToggle = { viewModel.setActive(c, !c.active) },
                onDelete = { deleting = c })
        }
    }

    form?.let { (row) ->
        CategoryFormDialog(row, onDismiss = { form = null }) { body -> viewModel.save(row, body) }
    }
    deleting?.let { c ->
        AlertDialog(
            onDismissRequest = { deleting = null },
            title = { Text("حذف القطاع؟") },
            text = { Text(CategoryRules.deleteMessage(c)) },
            confirmButton = {
                TextButton(onClick = { deleting = null; viewModel.delete(c) }) {
                    Text("حذف", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = { TextButton(onClick = { deleting = null }) { Text("إلغاء") } }
        )
    }
}

/** The form open: a new sector ([row] null) or an edit. */
private data class FormTarget(val row: CategoryRow?)

@Composable
private fun CategoryCard(c: CategoryRow, onEdit: () -> Unit, onToggle: () -> Unit, onDelete: () -> Unit) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.Top) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(c.nameAr, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
                    Text(c.nameEn, style = MaterialTheme.typography.bodySmall.copy(textDirection = TextDirection.Ltr),
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                AdminBadge(CategoryRules.status(c),
                    if (c.active) MaterialTheme.colorScheme.tertiary else MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Muted(CategoryRules.orderLine(c))
            Muted(CategoryRules.usageLine(c))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = onEdit) { Text("تعديل") }
                if (c.canStop) OutlinedButton(onClick = onToggle) { Text(CategoryRules.toggleLabel(c)) }
                if (c.canDelete) {
                    OutlinedButton(
                        onClick = onDelete,
                        colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)
                    ) { Text("حذف") }
                }
            }
        }
    }
}

/** «قطاع جديد» / «تعديل القطاع» (iOS CategoryForm): [onSave] returns the error to show, or null when saved. */
@Composable
private fun CategoryFormDialog(
    row: CategoryRow?,
    onDismiss: () -> Unit,
    onSave: suspend (CategoryBody) -> String?,
) {
    val initial = remember(row) { CategoryRules.initialFields(row) }
    var nameAr by remember(row) { mutableStateOf(initial[0]) }
    var nameEn by remember(row) { mutableStateOf(initial[1]) }
    var keywords by remember(row) { mutableStateOf(initial[2]) }
    var order by remember(row) { mutableStateOf(initial[3]) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text(if (row == null) CategoryRules.NEW_TITLE else CategoryRules.EDIT_TITLE) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(value = nameAr, onValueChange = { nameAr = it }, label = { Text("الاسم بالعربية") },
                    singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(value = nameEn, onValueChange = { nameEn = it },
                    label = { Text("الاسم بالإنجليزية (يظهر للمتبرعين)") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth())
                OutlinedTextField(value = keywords, onValueChange = { keywords = it },
                    label = { Text("كلمات إضافية لمطابقة اختيار المتبرع (اختيارية، مفصولة بفواصل)") },
                    modifier = Modifier.fillMaxWidth())
                OutlinedTextField(value = order, onValueChange = { order = it.digitsOnly() }, label = { Text("الترتيب") },
                    singleLine = true, visualTransformation = ArabicDigitsTransformation,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.fillMaxWidth())
                row?.let { Muted(CategoryRules.codeLine(it)) }
                FieldError(error)
            }
        },
        confirmButton = {
            TextButton(
                enabled = !busy && CategoryRules.canSave(nameAr, nameEn),
                onClick = {
                    busy = true
                    scope.launch {
                        val failure = onSave(CategoryRules.body(nameAr, nameEn, keywords, order))
                        busy = false
                        if (failure == null) onDismiss() else error = failure
                    }
                }
            ) { if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("حفظ") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("إلغاء") } }
    )
}
