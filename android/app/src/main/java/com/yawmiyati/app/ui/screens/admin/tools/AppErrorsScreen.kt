package com.yawmiyati.app.ui.screens.admin.tools

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Card
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.AppErrorRules
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.screens.admin.AdminBadge
import com.yawmiyati.app.ui.screens.admin.reserve.EmptyLine
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.viewmodels.AdminAppErrorsViewModel

/**
 * «أخطاء قراءة الردود»: what the apps could not read, as they reported it (backend audit/client_errors.py). Search by
 * the code a user sends («رمز الخطأ: I-3F9A2C»). Kept 30 days; no personal data.
 */
@Composable
fun AppErrorsScreen(onBack: () -> Unit, viewModel: AdminAppErrorsViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val query by viewModel.query.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    val focus = LocalFocusManager.current

    ReserveScaffold(
        title = "أخطاء قراءة الردود", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
        header = {
            item {
                OutlinedTextField(
                    value = query, onValueChange = viewModel::setQuery,
                    placeholder = { Text(AppErrorRules.SEARCH_LABEL) },
                    leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
                    singleLine = true, textStyle = latinFieldTextStyle(),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { focus.clearFocus(); viewModel.load() }),
                    modifier = Modifier.fillMaxWidth()
                )
            }
        }
    ) { rows ->
        if (rows.isEmpty()) item { EmptyLine(AppErrorRules.emptyMessage(query)) }
        items(rows, key = { "app-error-${it.id}" }) { e ->
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(e.code, style = MaterialTheme.typography.titleMedium.ltr(), fontWeight = FontWeight.Bold)
                        Spacer(Modifier.weight(1f))
                        AdminBadge(AppErrorRules.platform(e), MaterialTheme.colorScheme.primary)
                    }
                    LtrLine(e.path, MaterialTheme.typography.bodyMedium)
                    LtrLine(AppErrorRules.versionLine(e), MaterialTheme.typography.bodySmall,
                        MaterialTheme.colorScheme.onSurfaceVariant)
                    Muted(AppErrorRules.countLine(e))
                }
            }
        }
    }
}
