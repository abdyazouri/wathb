package com.yawmiyati.app.ui.screens.admin

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.admin.PayeeWalletRules
import com.yawmiyati.app.data.api.AdminWorkerProfile
import com.yawmiyati.app.data.api.PayableAssignment
import com.yawmiyati.app.data.auth.WageWalletChoice
import com.yawmiyati.app.ui.components.latinFieldTextStyle
import com.yawmiyati.app.ui.screens.admin.fund.ChoiceChips
import com.yawmiyati.app.ui.screens.admin.programmes.FieldError
import com.yawmiyati.app.ui.screens.admin.reserve.EmptyLine
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.viewmodels.AdminWorkerWalletViewModel
import kotlinx.coroutines.launch

/**
 * «تغيير محفظة الأجر» for one assignment whose wage is not declared paid yet (iOS PayeeWalletSheet): the provider
 * (only once the server allows another than Jawwal Pay), the number and the reason. [onDone] gets the sentence to show.
 */
@Composable
internal fun PayeeWalletDialog(assignment: String, jobTitle: String, onDismiss: () -> Unit, onDone: (String) -> Unit) {
    val repository = remember { AdminToolsRepository() }
    val choice by WageWalletChoice.enabled.collectAsState()
    var provider by remember { mutableStateOf(PayeeWalletRules.DEFAULT_PROVIDER) }
    var number by remember { mutableStateOf("") }
    var note by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text(PayeeWalletRules.TITLE) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Muted(PayeeWalletRules.intro(jobTitle))
                if (choice) ChoiceChips(PayeeWalletRules.PROVIDERS, provider) { provider = it }
                OutlinedTextField(
                    value = number, onValueChange = { number = it }, label = { Text("رقم الجوال في المحفظة") },
                    singleLine = true, textStyle = latinFieldTextStyle(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                    modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(value = note, onValueChange = { note = it }, label = { Text("السبب (مطلوب)") },
                    modifier = Modifier.fillMaxWidth())
                FieldError(error)
            }
        },
        confirmButton = {
            TextButton(
                enabled = !busy && PayeeWalletRules.canSave(number, note),
                onClick = {
                    busy = true
                    error = null
                    scope.launch {
                        val r = repository.setPayeeWallet(assignment, PayeeWalletRules.request(provider, number, note))
                        busy = false
                        when (r) {
                            is AdminResult.Success -> { onDone(PayeeWalletRules.doneMessage(r.data)); onDismiss() }
                            is AdminResult.Error -> error = r.message
                        }
                    }
                }
            ) { if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("حفظ") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = onDismiss) { Text("إلغاء") } }
    )
}

/**
 * «العمال» ← «محفظة الأجر» (iOS WorkerPayableAssignmentsSheet): the worker's accepted assignments whose wage is not
 * declared paid yet, to change the wallet frozen on one of them the same day (the worker called: he cannot receive
 * there).
 */
@Composable
internal fun WorkerWalletScreen(worker: AdminWorkerProfile, onBack: () -> Unit) {
    val viewModel: AdminWorkerWalletViewModel =
        viewModel(key = "worker-wallet-${worker.id}") { AdminWorkerWalletViewModel(worker.id) }
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var changing by remember { mutableStateOf<PayableAssignment?>(null) }

    ReserveScaffold(
        title = PayeeWalletRules.screenTitle(worker.fullName), onBack = onBack, state = state, snackbar = snackbar,
        message = message, onMessageShown = viewModel::messageShown, onRefresh = viewModel::load,
    ) { rows ->
        if (rows.isEmpty()) item { EmptyLine(PayeeWalletRules.EMPTY) }
        items(rows, key = { it.assignment }) { a ->
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(a.jobTitle, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
                    Muted(PayeeWalletRules.subtitle(a))
                    Text(PayeeWalletRules.walletLine(a), style = MaterialTheme.typography.bodyMedium)
                    TextButton(onClick = { changing = a }) { Text(PayeeWalletRules.TITLE) }
                }
            }
        }
    }

    changing?.let { a ->
        PayeeWalletDialog(a.assignment, a.jobTitle, onDismiss = { changing = null }, onDone = viewModel::changed)
    }
}
