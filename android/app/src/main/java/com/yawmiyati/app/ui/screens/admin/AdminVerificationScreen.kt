package com.yawmiyati.app.ui.screens.admin

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ExitToApp
import androidx.compose.material.icons.filled.Payments
import androidx.compose.material3.Badge
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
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
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.api.AdminBusinessProfile
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.ui.components.SupportWhatsappButton
import com.yawmiyati.app.viewmodels.AdminUiState
import com.yawmiyati.app.viewmodels.AdminViewModel
import com.yawmiyati.app.viewmodels.VerifyActionState
import com.yawmiyati.app.ui.utils.StatusLabels
import com.yawmiyati.app.ui.components.PullableState
import com.yawmiyati.app.ui.components.Refreshable

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminVerificationScreen(
    onLogout: () -> Unit,
    onOpenBusiness: (AdminBusinessProfile) -> Unit,
    onWageReview: () -> Unit = {},
    viewModel: AdminViewModel = viewModel(),
    authViewModel: com.yawmiyati.app.viewmodels.AuthViewModel = viewModel()
) {
    val uiState by viewModel.uiState.collectAsState()
    val actionState by viewModel.actionState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }

    var selectedFilter by rememberSaveable { mutableStateOf<String?>(null) }

    LaunchedEffect(actionState) {
        when (val s = actionState) {
            is VerifyActionState.Error -> {
                snackbarHostState.showSnackbar(s.message)
                viewModel.resetActionState()
            }
            else -> {}
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("مراجعة الأعمال التجارية") },
                actions = {
                    IconButton(onClick = onWageReview) {
                        Icon(Icons.Filled.Payments, contentDescription = "مراجعة الدفعات")
                    }
                    IconButton(onClick = { authViewModel.logout(); onLogout() }) {
                        Icon(Icons.AutoMirrored.Filled.ExitToApp, contentDescription = "تسجيل الخروج")
                    }
                }
            )
        },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { padding ->

        Column(modifier = Modifier.padding(padding)) {
            // Status filter chips
            val filters = listOf(
                null to "الكل",
                "PENDING" to "معلق",
                "APPROVED" to "موافق",
                "REJECTED" to "مرفوض",
                "SUSPENDED" to "موقوف"
            )
            LazyRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
            ) {
                items(filters) { (value, label) ->
                    FilterChip(
                        selected = selectedFilter == value,
                        onClick = {
                            selectedFilter = value
                            viewModel.loadBusinesses(value)
                        },
                        label = { Text(label) }
                    )
                }
            }

            Refreshable(
                isRefreshing = false,
                onRefresh = { viewModel.loadBusinesses(selectedFilter) },
                modifier = Modifier
            ) {
                when (val state = uiState) {
                    is AdminUiState.Loading -> PullableState { LoadingIndicator() }
                    is AdminUiState.Error   -> PullableState { ErrorMessage(
                        message = state.message,
                        onRetry = { viewModel.loadBusinesses(selectedFilter) }
                    ) }
                    is AdminUiState.Empty   -> PullableState {
                        Text(
                            text = "لا توجد نتائج",
                            modifier = Modifier.padding(32.dp),
                            style = MaterialTheme.typography.bodyLarge,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                    is AdminUiState.Success -> {
                        LazyColumn(
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                            modifier = Modifier.padding(horizontal = 16.dp)
                        ) {
                            items(state.businesses, key = { it.id }) { business ->
                                BusinessCard(
                                    business = business,
                                    onClick = { onOpenBusiness(business) }
                                )
                            }
                            item {
                                SupportWhatsappButton(
                                    modifier = Modifier.padding(horizontal = 4.dp, vertical = 8.dp)
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun BusinessCard(business: AdminBusinessProfile, onClick: () -> Unit) {
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick)
    ) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = business.legalName,
                    style = MaterialTheme.typography.titleMedium
                )
                StatusBadge(business.verificationStatus)
            }
            if (!business.email.isNullOrBlank()) {
                Text(
                    text = business.email,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            if (!business.locationCity.isNullOrBlank()) {
                Text(
                    text = business.locationCity,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
    }
}

@Composable
private fun StatusBadge(status: String) {
    val label = StatusLabels.verificationForAdmin(status)
    val color = when (status) {
        "APPROVED"  -> MaterialTheme.colorScheme.primary
        "REJECTED"  -> MaterialTheme.colorScheme.error
        "SUSPENDED" -> MaterialTheme.colorScheme.tertiary
        else        -> MaterialTheme.colorScheme.secondary
    }
    Badge(containerColor = color) { Text(label) }
}
