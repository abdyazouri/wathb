package com.yawmiyati.app.ui.screens.business

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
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
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.api.DailySupportResponse
import com.yawmiyati.app.data.api.SupportPaymentResponse
import com.yawmiyati.app.data.programmes.DailySupportFormat
import com.yawmiyati.app.data.programmes.SupportItem
import com.yawmiyati.app.data.programmes.SupportPaymentFormat
import com.yawmiyati.app.ui.components.EmptyState
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.ui.components.PullableState
import com.yawmiyati.app.ui.components.Refreshable
import com.yawmiyati.app.ui.theme.ErrorRed
import com.yawmiyati.app.ui.theme.ErrorRedContainer
import com.yawmiyati.app.ui.theme.WathbDeepTeal
import com.yawmiyati.app.ui.theme.WathbGoldLight
import com.yawmiyati.app.ui.theme.WathbTealLight
import com.yawmiyati.app.viewmodels.SupportPaymentActionState
import com.yawmiyati.app.viewmodels.SupportPaymentAnswer
import com.yawmiyati.app.viewmodels.SupportPaymentsUiState
import com.yawmiyati.app.viewmodels.SupportPaymentsViewModel

/**
 * «حسابي ← دفعات الدعم»: weekly payments an institution recorded for this business and daily support
 * from the Wathb fund, newest first, to confirm or deny.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SupportPaymentsScreen(
    onBack: () -> Unit,
    viewModel: SupportPaymentsViewModel = viewModel()
) {
    val uiState by viewModel.uiState.collectAsState()
    val actionState by viewModel.actionState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }
    var notReceivedTarget by remember { mutableStateOf<SupportItem?>(null) }

    // The snackbar is shown before the state is reset: resetting first restarts this effect and cancels it.
    LaunchedEffect(actionState) {
        when (val s = actionState) {
            is SupportPaymentActionState.Done -> {
                notReceivedTarget = null
                snackbarHostState.showSnackbar(
                    when (s.answer) {
                        SupportPaymentAnswer.CONFIRMED -> "تم تأكيد الاستلام"
                        SupportPaymentAnswer.NOT_RECEIVED -> "أبلغنا فريق وَثْب"
                    }
                )
                viewModel.resetActionState()
            }
            is SupportPaymentActionState.Error -> {
                notReceivedTarget = null
                snackbarHostState.showSnackbar(s.message)
                viewModel.resetActionState()
            }
            else -> {}
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("دفعات الدعم") },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع")
                    }
                }
            )
        },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { padding ->
        Refreshable(
            isRefreshing = false,
            onRefresh = { viewModel.load() },
            modifier = Modifier.padding(padding)
        ) {
            when (val state = uiState) {
                is SupportPaymentsUiState.Loading -> PullableState { LoadingIndicator() }
                is SupportPaymentsUiState.Empty -> PullableState { EmptyState(
                    message = "لا توجد دفعات دعم بعد.",
                    modifier = Modifier.fillMaxSize()
                ) }
                is SupportPaymentsUiState.Error -> PullableState { ErrorMessage(
                    message = state.message,
                    onRetry = { viewModel.load() }
                ) }
                is SupportPaymentsUiState.Success -> LazyColumn(
                    modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    item { Spacer(Modifier.height(8.dp)) }
                    items(state.items, key = { it.key }) { item ->
                        val busy = actionState is SupportPaymentActionState.Loading
                        val confirming = (actionState as? SupportPaymentActionState.Loading)
                            ?.let { it.itemKey == item.key && it.answer == SupportPaymentAnswer.CONFIRMED } == true
                        when (item) {
                            is SupportItem.Weekly -> SupportPaymentCard(
                                payment = item.payment,
                                enabled = !busy,
                                confirming = confirming,
                                onConfirm = { viewModel.confirm(item) },
                                onNotReceived = { notReceivedTarget = item }
                            )
                            is SupportItem.Daily -> DailySupportCard(
                                day = item.day,
                                enabled = !busy,
                                confirming = confirming,
                                onConfirm = { viewModel.confirm(item) },
                                onNotReceived = { notReceivedTarget = item }
                            )
                        }
                    }
                    item { Spacer(Modifier.height(16.dp)) }
                }
            }
        }
    }

    notReceivedTarget?.let { item ->
        val loading = actionState is SupportPaymentActionState.Loading
        val daily = item is SupportItem.Daily
        AlertDialog(
            onDismissRequest = { if (!loading) notReceivedTarget = null },
            title = { Text(if (daily) "لم تصلك حصة الدعم؟" else "لم تستلم الدفعة؟") },
            text = {
                Text(
                    if (daily) "هل أنت متأكد أن حصة الدعم عن هذا اليوم لم تصلك؟ سيتواصل فريق وَثْب معك."
                    else "هل أنت متأكد أنك لم تستلم هذه الدفعة؟ سيتواصل فريق وَثْب معك ومع المؤسسة.",
                    style = MaterialTheme.typography.bodyMedium
                )
            },
            confirmButton = {
                TextButton(onClick = { viewModel.reportNotReceived(item) }, enabled = !loading) {
                    Text(if (daily) "نعم، لم يصلني" else "نعم، لم أستلمها", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = {
                TextButton(onClick = { notReceivedTarget = null }, enabled = !loading) { Text("تراجع") }
            }
        )
    }
}

@Composable
private fun SupportPaymentCard(
    payment: SupportPaymentResponse,
    enabled: Boolean,
    confirming: Boolean,
    onConfirm: () -> Unit,
    onNotReceived: () -> Unit,
) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Text(
                    payment.institution,
                    style = MaterialTheme.typography.titleSmall,
                    modifier = Modifier.weight(1f)
                )
                SupportPaymentStatusBadge(payment)
            }
            Text(
                SupportPaymentFormat.weekLine(payment),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Text(
                SupportPaymentFormat.amount(payment),
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold
            )
            SupportPaymentFormat.reference(payment)?.let {
                Text(
                    it,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            if (payment.isPending) {
                Spacer(Modifier.height(4.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Button(onClick = onConfirm, enabled = enabled, modifier = Modifier.weight(1f)) {
                        if (confirming) {
                            CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                        } else {
                            Text("تأكيد الاستلام")
                        }
                    }
                    OutlinedButton(onClick = onNotReceived, enabled = enabled, modifier = Modifier.weight(1f)) {
                        Text("لم أستلمها")
                    }
                }
            }
        }
    }
}

@Composable
private fun SupportPaymentStatusBadge(payment: SupportPaymentResponse) {
    StatusBadge(SupportPaymentFormat.status(payment), payment.status)
}

/** The same badge colours for both kinds: answer states and the daily states (PAID, READY, WAITING, HELD). */
@Composable
private fun StatusBadge(text: String, status: String?) {
    val (container, content) = when (status) {
        "PENDING", "READY" -> WathbGoldLight to Color(0xFF6B4A00)
        "CONFIRMED", "PAID" -> WathbTealLight to WathbDeepTeal
        "NOT_RECEIVED", "HELD" -> ErrorRedContainer to ErrorRed
        else -> MaterialTheme.colorScheme.surfaceVariant to MaterialTheme.colorScheme.onSurfaceVariant
    }
    Surface(shape = MaterialTheme.shapes.small, color = container, contentColor = content) {
        Text(
            text,
            style = MaterialTheme.typography.labelSmall,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
        )
    }
}

/** A day of support from the Wathb fund: date, workers, amount, its state and, once paid, the business's answer. */
@Composable
private fun DailySupportCard(
    day: DailySupportResponse,
    enabled: Boolean,
    confirming: Boolean,
    onConfirm: () -> Unit,
    onNotReceived: () -> Unit,
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Text(
                    DailySupportFormat.title(day),
                    style = MaterialTheme.typography.titleSmall,
                    modifier = Modifier.weight(1f)
                )
                StatusBadge(DailySupportFormat.state(day), day.state)
            }
            Text(
                "${DailySupportFormat.date(day)} · ${DailySupportFormat.workers(day.workers)}",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            day.programme?.name?.takeIf { it.isNotBlank() }?.let {
                Text(
                    it,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            Text(
                DailySupportFormat.amount(day),
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold
            )
            DailySupportFormat.reference(day)?.let {
                Text(
                    it,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            DailySupportFormat.status(day)?.let { StatusBadge(it, day.status) }
            if (day.canAnswer) {
                Spacer(Modifier.height(4.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Button(onClick = onConfirm, enabled = enabled, modifier = Modifier.weight(1f)) {
                        if (confirming) {
                            CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                        } else {
                            Text("استلمت")
                        }
                    }
                    OutlinedButton(onClick = onNotReceived, enabled = enabled, modifier = Modifier.weight(1f)) {
                        Text("لم يصلني")
                    }
                }
            }
        }
    }
}
