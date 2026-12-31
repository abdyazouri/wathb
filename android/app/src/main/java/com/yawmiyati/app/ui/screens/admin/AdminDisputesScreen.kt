package com.yawmiyati.app.ui.screens.admin

import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.api.PeriodPayResponse
import com.yawmiyati.app.data.placements.PlacementsGate
import com.yawmiyati.app.ui.screens.placements.PeriodSettleDialog
import com.yawmiyati.app.ui.screens.placements.PlacementActionEffect
import com.yawmiyati.app.ui.screens.placements.PlacementBadge
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.ui.utils.toShekels
import com.yawmiyati.app.viewmodels.AdminPeriodPaysViewModel
import com.yawmiyati.app.viewmodels.AdminRow
import com.yawmiyati.app.viewmodels.PlacementAction
import com.yawmiyati.app.viewmodels.PlacementLogic
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Call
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
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.api.DisputeResponse
import com.yawmiyati.app.data.api.WageObligationResponse
import com.yawmiyati.app.ui.components.EmptyState
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.viewmodels.AdminDisputesViewModel
import com.yawmiyati.app.viewmodels.DisputeActionState
import com.yawmiyati.app.viewmodels.DisputesUiState
import com.yawmiyati.app.viewmodels.canSettleWage
import com.yawmiyati.app.ui.utils.toArabicAmountDisplay
import com.yawmiyati.app.ui.utils.StatusLabels
import com.yawmiyati.app.ui.components.PullableState
import com.yawmiyati.app.ui.components.Refreshable
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toLocalPhone

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminDisputesScreen(
    onBack: (() -> Unit)? = null,
    viewModel: AdminDisputesViewModel = viewModel()
) {
    val uiState by viewModel.uiState.collectAsState()
    val actionState by viewModel.actionState.collectAsState()
    val staleWages by viewModel.staleWages.collectAsState()
    val unpaidWages by viewModel.unpaidWages.collectAsState()
    val phoneResolveState by viewModel.phoneResolveState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }

    var resolveDialog by remember { mutableStateOf<Pair<DisputeResponse, String>?>(null) }
    var phoneResolveTarget by remember { mutableStateOf<WageObligationResponse?>(null) }
    var walletFor by remember { mutableStateOf<WageObligationResponse?>(null) }
    var walletDone by remember { mutableStateOf<String?>(null) }

    // «فرص العمل الممتدة» (docs/PLACEMENTS.md, section 12): a placement day's wage or dispute is marked, and a disputed
    // period is settled through the period, never day by day. Nothing is loaded while placements are off.
    val periodViewModel: AdminPeriodPaysViewModel = viewModel()
    val rules by AppRules.current.collectAsState()
    val marks by periodViewModel.marks.collectAsState()
    val periodAction by periodViewModel.action.collectAsState()
    var settleDialog by remember { mutableStateOf<Pair<PeriodPayResponse, String>?>(null) }
    LaunchedEffect(rules) { if (PlacementsGate.enabled(rules)) periodViewModel.load() }
    PlacementActionEffect(periodAction, snackbarHostState, { periodViewModel.resetAction() }) {
        settleDialog = null
        viewModel.load(); viewModel.loadStaleWages(); viewModel.loadUnpaidWages(); periodViewModel.load()
    }
    settleDialog?.let { (pay, action) ->
        PeriodSettleDialog(pay, action, isLoading = periodAction is PlacementAction.Loading, onDismiss = { settleDialog = null }) { notes ->
            periodViewModel.settle(pay.id, action, notes)
        }
    }

    LaunchedEffect(walletDone) {
        walletDone?.let { snackbarHostState.showSnackbar(it); walletDone = null }
    }

    LaunchedEffect(actionState) {
        when (val s = actionState) {
            is DisputeActionState.Success -> {
                snackbarHostState.showSnackbar("تم تحديث النزاع بنجاح")
                viewModel.resetActionState()
                resolveDialog = null
            }
            is DisputeActionState.Error -> {
                snackbarHostState.showSnackbar(s.message)
                viewModel.resetActionState()
            }
            else -> {}
        }
    }

    LaunchedEffect(phoneResolveState) {
        when (val s = phoneResolveState) {
            is DisputeActionState.Success -> {
                snackbarHostState.showSnackbar("تم تسجيل قرار المكالمة")
                viewModel.resetPhoneResolveState()
                phoneResolveTarget = null
            }
            is DisputeActionState.Error -> {
                snackbarHostState.showSnackbar(s.message)
                viewModel.resetPhoneResolveState()
            }
            else -> {}
        }
    }

    resolveDialog?.let { (dispute, action) ->
        ResolveDialog(
            dispute = dispute,
            action = action,
            isLoading = actionState is DisputeActionState.Loading,
            onDismiss = { resolveDialog = null },
            onConfirm = { notes ->
                if (action == "resolve") viewModel.resolve(dispute.id, notes)
                else viewModel.settleWage(dispute, action, notes)
            }
        )
    }

    phoneResolveTarget?.let { obligation ->
        PhoneResolveDialog(
            obligation = obligation,
            isLoading = phoneResolveState is DisputeActionState.Loading,
            onDismiss = { phoneResolveTarget = null },
            onConfirm = { action, notes -> viewModel.phoneResolveWage(obligation.id, action, notes) }
        )
    }

    walletFor?.let { wage ->
        PayeeWalletDialog(wage.assignment, wage.jobTitle, onDismiss = { walletFor = null }, onDone = { walletDone = it })
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("نزاعات الأجور") },
                navigationIcon = {
                    if (onBack != null) {
                        IconButton(onClick = onBack) {
                            Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع")
                        }
                    }
                }
            )
        },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { padding ->
        Column(modifier = Modifier.fillMaxSize().padding(padding)) {
            if (unpaidWages.isNotEmpty()) {
                Text(
                    "أجور لم تُدفع منذ ٣ أيام",
                    style = MaterialTheme.typography.titleMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
                )
                unpaidWages.forEach { obligation ->
                    UnpaidWageCard(
                        obligation = obligation,
                        periodPay = marks.payOf(obligation.id),
                        onChangeWallet = { walletFor = obligation },
                        modifier = Modifier.padding(horizontal = 16.dp).padding(bottom = 8.dp)
                    )
                }
                HorizontalDivider(modifier = Modifier.padding(vertical = 4.dp))
            }

            if (staleWages.isNotEmpty()) {
                Text(
                    "بانتظار إقرار العامل",
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
                )
                // one card per period: a period awaiting the worker covers many days, settled once
                PlacementLogic.groupByPeriod(staleWages, { it.id }, { marks.payOf(it) }).forEach { row ->
                    when (row) {
                        is AdminRow.Single -> StaleWageCard(
                            obligation = row.item,
                            isActionLoading = phoneResolveState is DisputeActionState.Loading,
                            onAction = { phoneResolveTarget = row.item },
                            modifier = Modifier
                                .padding(horizontal = 16.dp)
                                .padding(bottom = 8.dp)
                        )
                        is AdminRow.Period -> PeriodCard(
                            pay = row.pay, who = row.items.first().let { it.workerName ?: it.workerPhone.toLocalPhone() },
                            line = "تاريخ الإعلان: ${row.items.first().declarations.firstOrNull()?.declaredAt?.let(::formatArabicDate) ?: "بلا تاريخ"}",
                            showButtons = true, isActionLoading = periodAction is PlacementAction.Loading,
                            onSettlePeriod = { pay, action -> settleDialog = pay to action },
                            modifier = Modifier.padding(horizontal = 16.dp).padding(bottom = 8.dp)
                        )
                    }
                }
                HorizontalDivider(modifier = Modifier.padding(vertical = 4.dp))
            }

            Refreshable(
                isRefreshing = false,
                onRefresh = { viewModel.load(); viewModel.loadStaleWages(); viewModel.loadUnpaidWages() },
                modifier = Modifier
            ) {
                when (val state = uiState) {
                    is DisputesUiState.Loading -> PullableState { LoadingIndicator() }
                    is DisputesUiState.Empty -> PullableState { EmptyState(
                        message = "لا توجد نزاعات أجور مفتوحة",
                        modifier = Modifier.fillMaxSize()
                    ) }
                    is DisputesUiState.Error -> PullableState { ErrorMessage(
                        message = state.message,
                        onRetry = { viewModel.load() },
                        modifier = Modifier.fillMaxSize()
                    ) }
                    is DisputesUiState.Success -> LazyColumn(
                        modifier = Modifier
                            .fillMaxSize()
                            .padding(horizontal = 16.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        item { Spacer(Modifier.height(8.dp)) }
                        // a disputed period's days share one card; an ordinary day's dispute keeps its own
                        val rows = PlacementLogic.groupByPeriod(state.disputes, { it.wageObligation }, { marks.payOf(it) })
                        items(rows, key = { row -> if (row is AdminRow.Period) "period-${row.pay.id}" else (row as AdminRow.Single).item.id }) { row ->
                            when (row) {
                                is AdminRow.Single -> DisputeCard(
                                    dispute = row.item,
                                    isActionLoading = actionState is DisputeActionState.Loading,
                                    onAction = { action -> resolveDialog = row.item to action }
                                )
                                is AdminRow.Period -> {
                                    val open = row.items.count { it.status in listOf("OPEN", "IN_REVIEW") }
                                    PeriodCard(
                                        pay = row.pay, who = row.items.first().raisedByPhone.toLocalPhone(),
                                        line = "${row.items.first().description} · تاريخ الرفع: ${formatArabicDate(row.items.first().createdAt)}" +
                                            " · نزاعات الأيام: ${row.items.size.toArabic()}" + (if (open in 1 until row.items.size) " (${open.toArabic()} مفتوحة)" else ""),
                                        status = if (open > 0) "OPEN" else "RESOLVED",
                                        showButtons = open > 0, isActionLoading = periodAction is PlacementAction.Loading,
                                        onSettlePeriod = { pay, action -> settleDialog = pay to action }
                                    )
                                }
                            }
                        }
                        item { Spacer(Modifier.height(16.dp)) }
                    }
                }
            }
        }
    }
}

/** A wage due 3+ days with no payment declared: call the business. */
@Composable
private fun UnpaidWageCard(obligation: WageObligationResponse, periodPay: PeriodPayResponse? = null, onChangeWallet: () -> Unit, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val phone = obligation.businessPhone.orEmpty()
    Card(modifier = modifier.fillMaxWidth()) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(obligation.businessName ?: "صاحب العمل", style = MaterialTheme.typography.titleSmall)
                    Text("العامل: ${obligation.workerName ?: obligation.workerPhone.toLocalPhone()}", style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                if (phone.isNotBlank()) {
                    IconButton(onClick = {
                        context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$phone")))
                    }) {
                        Icon(Icons.Filled.Call, contentDescription = "اتصل بصاحب العمل")
                    }
                }
            }
            Text(obligation.jobTitle, style = MaterialTheme.typography.bodyMedium)
            Text(obligation.amountDisplay.toArabicAmountDisplay(), style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.error)
            Text("مستحق منذ: ${formatArabicDate(obligation.dueDate)}", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (periodPay != null) PeriodMark(periodPay)
            // The worker cannot receive at the wallet frozen on this assignment (before the wage is declared).
            TextButton(onClick = onChangeWallet) { Text("تغيير محفظة الأجر") }
        }
    }
}

@Composable
private fun StaleWageCard(
    obligation: WageObligationResponse,
    periodPay: PeriodPayResponse? = null,
    isActionLoading: Boolean,
    onAction: () -> Unit,
    onSettlePeriod: (PeriodPayResponse, String) -> Unit = { _, _ -> },
    modifier: Modifier = Modifier
) {
    val context = LocalContext.current
    val phone = obligation.workerPhone
    Card(modifier = modifier.fillMaxWidth()) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(obligation.workerName ?: phone.toLocalPhone(), style = MaterialTheme.typography.titleSmall)
                    Text(phone.toLocalPhone(), style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                IconButton(onClick = {
                    context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$phone")))
                }) {
                    Icon(Icons.Filled.Call, contentDescription = "اتصل")
                }
            }
            Text(obligation.jobTitle, style = MaterialTheme.typography.bodyMedium)
            Text(obligation.amountDisplay.toArabicAmountDisplay(), style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.primary)
            Text(
                "تاريخ الإعلان: ${obligation.declarations.firstOrNull()?.declaredAt?.let(::formatArabicDate) ?: "بلا تاريخ"}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            if (periodPay != null) {
                // A placement day: the call's outcome is recorded for the whole period, not for this day.
                PeriodMark(periodPay)
                PeriodSettleButtons(isActionLoading) { action -> onSettlePeriod(periodPay, action) }
            } else Button(
                onClick = onAction,
                enabled = !isActionLoading,
                modifier = Modifier.fillMaxWidth()
            ) { Text("تسجيل نتيجة المكالمة") }
        }
    }
}

@Composable
private fun PhoneResolveDialog(
    obligation: WageObligationResponse,
    isLoading: Boolean,
    onDismiss: () -> Unit,
    onConfirm: (action: String, notes: String) -> Unit
) {
    var selectedAction by rememberSaveable { mutableStateOf("confirmed_by_phone") }
    var notes by rememberSaveable { mutableStateOf("") }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("نتيجة المكالمة") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("${obligation.workerName ?: obligation.workerPhone.toLocalPhone()} — ${obligation.amountDisplay.toArabicAmountDisplay()}")
                Text("اختر ما قاله العامل ثم اكتب ملاحظات المكالمة.", style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    RadioButton(
                        selected = selectedAction == "confirmed_by_phone",
                        onClick = { selectedAction = "confirmed_by_phone" }
                    )
                    Text("أكّد الاستلام")
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    RadioButton(
                        selected = selectedAction == "disputed_by_phone",
                        onClick = { selectedAction = "disputed_by_phone" }
                    )
                    Text("نفى الاستلام")
                }
                OutlinedTextField(
                    value = notes,
                    onValueChange = { notes = it },
                    label = { Text("ملاحظات المكالمة (مطلوبة)") },
                    supportingText = { Text("لا تكتب اسمًا أو رقم هاتف في الملاحظة") },
                    modifier = Modifier.fillMaxWidth(),
                    minLines = 2
                )
            }
        },
        confirmButton = {
            Button(
                onClick = { onConfirm(selectedAction, notes) },
                enabled = notes.isNotBlank() && !isLoading
            ) { Text("تأكيد") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss, enabled = !isLoading) { Text("إلغاء") }
        }
    )
}

@Composable
private fun DisputeCard(
    dispute: DisputeResponse,
    periodPay: PeriodPayResponse? = null,
    isActionLoading: Boolean,
    onAction: (action: String) -> Unit,
    onSettlePeriod: (PeriodPayResponse, String) -> Unit = { _, _ -> },
) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text(
                    text = dispute.raisedByPhone.toLocalPhone(),
                    style = MaterialTheme.typography.titleSmall,
                    modifier = Modifier.weight(1f)
                )
                DisputeStatusBadge(dispute.status)
            }
            Text(
                text = dispute.description,
                style = MaterialTheme.typography.bodyMedium
            )
            Text(
                text = "تاريخ الرفع: ${formatArabicDate(dispute.createdAt)}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            if (!dispute.resolutionNotes.isNullOrBlank()) {
                Text(
                    text = "ملاحظات: ${dispute.resolutionNotes}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            if (periodPay != null) {
                // A placement day's dispute: settled through the period (all its days at once), never day by day.
                PeriodMark(periodPay)
                if (dispute.status in listOf("OPEN", "IN_REVIEW")) PeriodSettleButtons(isActionLoading) { action -> onSettlePeriod(periodPay, action) }
            } else if (dispute.canSettleWage) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        onClick = { onAction("verify") },
                        enabled = !isActionLoading,
                        modifier = Modifier.weight(1f)
                    ) { Text("الدفع تم") }
                    OutlinedButton(
                        onClick = { onAction("reject") },
                        enabled = !isActionLoading,
                        colors = ButtonDefaults.outlinedButtonColors(
                            contentColor = MaterialTheme.colorScheme.error
                        ),
                        modifier = Modifier.weight(1f)
                    ) { Text("الدفع لم يتم") }
                }
            } else if (dispute.status in listOf("OPEN", "IN_REVIEW")) {
                OutlinedButton(
                    onClick = { onAction("resolve") },
                    enabled = !isActionLoading,
                    modifier = Modifier.fillMaxWidth()
                ) { Text("حل النزاع") }
            }
        }
    }
}

/** The clear mark of a placement day in the admin's lists: the period it belongs to and its amount. */
@Composable
private fun PeriodMark(pay: PeriodPayResponse) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
        PlacementBadge()
        Text("أجر الفترة ${pay.periodDisplay}: ${pay.totalAmount.toShekels()} · ${pay.statusDisplay.ifBlank { pay.status }}",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/**
 * One card for a whole period in the admin's lists (never one per covered day): the period, its amount, the number of
 * days, its status, and the period-level buttons once.
 */
@Composable
private fun PeriodCard(pay: PeriodPayResponse, who: String, line: String, status: String? = null, showButtons: Boolean,
                       isActionLoading: Boolean, onSettlePeriod: (PeriodPayResponse, String) -> Unit, modifier: Modifier = Modifier) {
    Card(modifier = modifier.fillMaxWidth()) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text(who, style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                if (status != null) DisputeStatusBadge(status) else PlacementBadge()
            }
            if (status != null) PlacementBadge()
            Text("أجر الفترة ${pay.periodDisplay}", style = MaterialTheme.typography.bodyMedium)
            Text(pay.totalAmount.toShekels(), style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
            Text("${pay.daysCount.toArabic()} يوم عمل · ${pay.statusDisplay.ifBlank { pay.status }}", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(line, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (showButtons) PeriodSettleButtons(isActionLoading) { action -> onSettlePeriod(pay, action) }
        }
    }
}

@Composable
private fun PeriodSettleButtons(isActionLoading: Boolean, onSettle: (action: String) -> Unit) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Button(onClick = { onSettle("verify") }, enabled = !isActionLoading, modifier = Modifier.weight(1f)) { Text("الدفع تم (الفترة)") }
        OutlinedButton(onClick = { onSettle("reject") }, enabled = !isActionLoading,
            colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error), modifier = Modifier.weight(1f)) { Text("الدفع لم يتم (الفترة)") }
    }
}

@Composable
private fun ResolveDialog(
    dispute: DisputeResponse,
    action: String,
    isLoading: Boolean,
    onDismiss: () -> Unit,
    onConfirm: (String) -> Unit,
) {
    var notes by rememberSaveable { mutableStateOf("") }
    val (actionLabel, consequence) = when (action) {
        "verify" -> "الدفع تم" to "سيُسجَّل الأجر مدفوعًا ويُغلق النزاع."
        "reject" -> "الدفع لم يتم" to "سيعود الأجر مستحقًا، وعلى صاحب العمل أن يدفع ويعلن الدفع من جديد."
        else     -> "حل النزاع" to "سيُغلق النزاع بهذه الملاحظة."
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("تأكيد: $actionLabel") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("المبلّغ: ${dispute.raisedByPhone.toLocalPhone()}")
                Text(consequence, style = MaterialTheme.typography.bodySmall)
                OutlinedTextField(
                    value = notes,
                    onValueChange = { notes = it },
                    label = { Text("ملاحظات (مطلوبة)") },
                    supportingText = { Text("لا تكتب اسمًا أو رقم هاتف في الملاحظة") },
                    modifier = Modifier.fillMaxWidth(),
                    minLines = 2
                )
            }
        },
        confirmButton = {
            Button(
                onClick = { onConfirm(notes) },
                enabled = notes.isNotBlank() && !isLoading
            ) { Text("تأكيد") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("إلغاء") }
        }
    )
}

@Composable
private fun DisputeStatusBadge(status: String) {
    val label = StatusLabels.dispute(status)
    val color = when (status) {
        "OPEN"      -> MaterialTheme.colorScheme.error
        "IN_REVIEW" -> MaterialTheme.colorScheme.secondary
        "RESOLVED"  -> MaterialTheme.colorScheme.tertiary
        "CLOSED"    -> MaterialTheme.colorScheme.onSurfaceVariant
        else        -> MaterialTheme.colorScheme.onSurfaceVariant
    }
    Surface(color = color.copy(alpha = 0.12f), shape = MaterialTheme.shapes.small) {
        Text(
            text = label, style = MaterialTheme.typography.labelSmall, color = color,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp)
        )
    }
}
