package com.yawmiyati.app.ui.screens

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
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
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
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.api.BlockResponse
import com.yawmiyati.app.data.moderation.ReportRules
import com.yawmiyati.app.ui.components.EmptyState
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.ui.components.PullableState
import com.yawmiyati.app.ui.components.Refreshable
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.viewmodels.BlockedListViewModel
import com.yawmiyati.app.viewmodels.BlockedUiState
import com.yawmiyati.app.viewmodels.UnblockState

/** «حسابي ← المحظورون»: the businesses (for a worker) or workers (for a business) I blocked. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BlockedListScreen(
    onBack: () -> Unit,
    viewModel: BlockedListViewModel = viewModel()
) {
    val uiState by viewModel.uiState.collectAsState()
    val unblockState by viewModel.unblockState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }
    var confirmTarget by remember { mutableStateOf<BlockResponse?>(null) }

    LaunchedEffect(unblockState) {
        when (val s = unblockState) {
            is UnblockState.Done -> {
                confirmTarget = null
                snackbarHostState.showSnackbar("تم إلغاء الحظر")
                viewModel.resetUnblockState()
            }
            is UnblockState.Error -> {
                confirmTarget = null
                snackbarHostState.showSnackbar(s.message)
                viewModel.resetUnblockState()
            }
            else -> {}
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("المحظورون") },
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
                is BlockedUiState.Loading -> PullableState { LoadingIndicator() }
                is BlockedUiState.Empty -> PullableState { EmptyState(
                    message = "لا يوجد أحد في قائمة المحظورين.",
                    modifier = Modifier.fillMaxSize()
                ) }
                is BlockedUiState.Error -> PullableState { ErrorMessage(
                    message = state.message,
                    onRetry = { viewModel.load() }
                ) }
                is BlockedUiState.Success -> LazyColumn(
                    modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    item { Spacer(Modifier.height(8.dp)) }
                    items(state.blocks, key = { it.id }) { block ->
                        BlockedRow(
                            block = block,
                            enabled = unblockState !is UnblockState.Loading,
                            onUnblock = { confirmTarget = block }
                        )
                    }
                    item { Spacer(Modifier.height(16.dp)) }
                }
            }
        }
    }

    confirmTarget?.let { block ->
        val loading = unblockState is UnblockState.Loading
        AlertDialog(
            onDismissRequest = { if (!loading) confirmTarget = null },
            title = { Text("إلغاء حظر ${displayName(block)}؟") },
            text = {
                Text(
                    if (block.role == "BUSINESS")
                        "ستظهر لك فرص العمل من هذه المنشأة من جديد، وستتمكن هي من رؤية طلباتك."
                    else
                        "سيرى هذا العامل فرص العمل التي تنشرها من جديد، وستظهر لك طلباته.",
                    style = MaterialTheme.typography.bodyMedium
                )
            },
            confirmButton = {
                TextButton(onClick = { viewModel.unblock(block.id) }, enabled = !loading) {
                    Text("إلغاء الحظر")
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmTarget = null }, enabled = !loading) { Text("تراجع") }
            }
        )
    }
}

private fun displayName(block: BlockResponse): String =
    block.name?.takeIf { it.isNotBlank() } ?: ReportRules.roleLabel(block.role)

@Composable
private fun BlockedRow(block: BlockResponse, enabled: Boolean, onUnblock: () -> Unit) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(displayName(block), style = MaterialTheme.typography.titleSmall)
                Text(
                    "محظور منذ ${formatArabicDate(block.createdAt)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            OutlinedButton(onClick = onUnblock, enabled = enabled) { Text("إلغاء الحظر") }
        }
    }
}
