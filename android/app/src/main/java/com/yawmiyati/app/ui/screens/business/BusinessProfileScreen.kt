package com.yawmiyati.app.ui.screens.business

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.BorderStroke
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ExitToApp
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Payments
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.viewmodels.AuthViewModel
import com.yawmiyati.app.viewmodels.BusinessProfileSaveState
import com.yawmiyati.app.viewmodels.BusinessProfileUiState
import com.yawmiyati.app.viewmodels.BusinessProfileViewModel
import com.yawmiyati.app.viewmodels.DeleteAccountState
import com.yawmiyati.app.ui.utils.StatusLabels
import com.yawmiyati.app.ui.components.BiometricLoginSwitch
import com.yawmiyati.app.ui.components.PullableState
import com.yawmiyati.app.ui.components.Refreshable
import com.yawmiyati.app.ui.components.passwordTransformation
import com.yawmiyati.app.ui.components.PasswordVisibilityToggle
import com.yawmiyati.app.ui.utils.toLocalPhone

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BusinessProfileScreen(
    onBack: () -> Unit,
    onLogout: (() -> Unit)? = null,
    onOpenBlocked: (() -> Unit)? = null,
    onOpenSupportPayments: (() -> Unit)? = null,
    onOpenReserve: (() -> Unit)? = null,
    viewModel: BusinessProfileViewModel = viewModel(),
    authViewModel: AuthViewModel = viewModel()
) {
    val uiState by viewModel.uiState.collectAsState()
    val saveState by viewModel.saveState.collectAsState()
    val deleteState by authViewModel.deleteState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }
    var showDeleteDialog by remember { mutableStateOf(false) }
    // «الرصيد المحجوز» shows once the feature is on for this business (hidden on an older server's 404).
    var reserveVisible by remember { mutableStateOf(false) }
    LaunchedEffect(onOpenReserve) {
        if (onOpenReserve != null) reserveVisible = com.yawmiyati.app.data.programmes.ReserveRepository().visible()
    }

    LaunchedEffect(deleteState) {
        if (deleteState is DeleteAccountState.Success) {
            authViewModel.resetDeleteState()
            onLogout?.invoke()
        }
    }

    LaunchedEffect(saveState) {
        when (saveState) {
            is BusinessProfileSaveState.Saved -> {
                snackbarHostState.showSnackbar("تم حفظ ملف المنشأة")
                viewModel.resetSaveState()
            }
            is BusinessProfileSaveState.Error -> {
                snackbarHostState.showSnackbar((saveState as BusinessProfileSaveState.Error).message)
                viewModel.resetSaveState()
            }
            else -> {}
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("ملف المنشأة") },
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
                is BusinessProfileUiState.Loading -> PullableState { LoadingIndicator() }
                is BusinessProfileUiState.Error   -> PullableState { ErrorMessage(
                    message = state.message,
                    onRetry = { viewModel.load() }
                ) }
                is BusinessProfileUiState.Success -> {
                    val profile = state.profile
                    var legalName       by remember(profile) { mutableStateOf(profile.legalName) }
                    var tradeName       by remember(profile) { mutableStateOf(profile.tradeName) }
                    var locationAddress by remember(profile) { mutableStateOf(profile.locationAddress) }
                    var locationCity    by remember(profile) { mutableStateOf(profile.locationCity) }
                    var contactName     by remember(profile) { mutableStateOf(profile.contactName) }
                    var contactPhone    by remember(profile) { mutableStateOf(profile.contactPhone) }
                    var jawwalPayWallet by remember(profile) { mutableStateOf(profile.jawwalPayWallet.toLocalPhone()) }
    
                    Column(
                        modifier = Modifier
                            .fillMaxSize()
                            .padding(horizontal = 16.dp)
                            // Edge-to-edge: the window does not shrink for the keyboard, so the
                            // last fields and «حفظ» must be padded above it to stay reachable.
                            .imePadding()
                            .verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        Spacer(Modifier.height(4.dp))
    
                        // Read-only info
                        if (profile.phone.isNotBlank()) {
                            Text(
                                text = "الهاتف: ${profile.phone}",
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                        // «تأكيد رقمي» / «رقم مؤكَّد» (only with sms_otp_enabled).
                        com.yawmiyati.app.ui.components.PhoneVerificationSection()
                        if (!profile.email.isNullOrBlank()) {
                            Text(
                                text = "البريد: ${profile.email}",
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
    
                        val verStatus = StatusLabels.verificationForOwner(profile.verificationStatus) to
                            when (profile.verificationStatus) {
                                "APPROVED"  -> MaterialTheme.colorScheme.primary
                                "PENDING"   -> MaterialTheme.colorScheme.secondary
                                "REJECTED"  -> MaterialTheme.colorScheme.error
                                "SUSPENDED" -> MaterialTheme.colorScheme.error
                                else        -> MaterialTheme.colorScheme.onSurfaceVariant
                            }
                        Surface(
                            color = verStatus.second.copy(alpha = 0.12f),
                            shape = MaterialTheme.shapes.small
                        ) {
                            Text(
                                verStatus.first,
                                style = MaterialTheme.typography.labelMedium,
                                color = verStatus.second,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp)
                            )
                        }
    
                        Spacer(Modifier.height(4.dp))
    
                        OutlinedTextField(
                            value = legalName,
                            onValueChange = { legalName = it },
                            label = { Text("الاسم القانوني") },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                        )
    
                        OutlinedTextField(
                            value = tradeName,
                            onValueChange = { tradeName = it },
                            label = { Text("الاسم التجاري") },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                        )
    
                        OutlinedTextField(
                            value = locationCity,
                            onValueChange = { locationCity = it },
                            label = { Text("المدينة") },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                        )
    
                        OutlinedTextField(
                            value = locationAddress,
                            onValueChange = { locationAddress = it },
                            label = { Text("العنوان") },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                        )
    
                        OutlinedTextField(
                            value = contactName,
                            onValueChange = { contactName = it },
                            label = { Text("اسم المسؤول") },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                        )
    
                        OutlinedTextField(
                            value = contactPhone,
                            onValueChange = { contactPhone = it },
                            label = { Text("هاتف التواصل") },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                        )

                        OutlinedTextField(
                            value = jawwalPayWallet,
                            onValueChange = { v -> jawwalPayWallet = v.filter { it.isDigit() || it == '+' }.take(14) },
                            label = { Text("رقم محفظة Jawwal Pay") },
                            supportingText = { Text("تدفع منها أجور العمال. مثال: 0599123456") },
                            keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
                                keyboardType = androidx.compose.ui.text.input.KeyboardType.Phone
                            ),
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true,
                        )
    
                        Spacer(Modifier.height(8.dp))
    
                        Button(
                            onClick = {
                                viewModel.save(
                                    legalName, tradeName, locationAddress,
                                    locationCity, contactName, contactPhone, jawwalPayWallet
                                )
                            },
                            modifier = Modifier.fillMaxWidth(),
                            enabled = saveState !is BusinessProfileSaveState.Saving,
                        ) {
                            Text(if (saveState is BusinessProfileSaveState.Saving) "جارٍ الحفظ..." else "حفظ")
                        }

                        if (onOpenSupportPayments != null) {
                            Spacer(Modifier.height(8.dp))
                            OutlinedButton(onClick = onOpenSupportPayments, modifier = Modifier.fillMaxWidth()) {
                                Icon(Icons.Filled.Payments, null, modifier = Modifier.padding(end = 8.dp))
                                Text("دفعات الدعم")
                            }
                        }

                        if (onOpenReserve != null && reserveVisible) {
                            Spacer(Modifier.height(8.dp))
                            OutlinedButton(onClick = onOpenReserve, modifier = Modifier.fillMaxWidth()) {
                                Icon(Icons.Filled.Lock, null, modifier = Modifier.padding(end = 8.dp))
                                Text("الرصيد المحجوز")
                            }
                        }
    
                        if (onLogout != null) {
                            Spacer(Modifier.height(8.dp))
                            OutlinedButton(
                                onClick = onLogout,
                                modifier = Modifier.fillMaxWidth(),
                                border = BorderStroke(1.dp, MaterialTheme.colorScheme.error),
                                colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)
                            ) {
                                Icon(Icons.AutoMirrored.Filled.ExitToApp, null, modifier = Modifier.padding(end = 8.dp))
                                Text("تسجيل الخروج")
                            }
                        }
    
                        Spacer(Modifier.height(8.dp))
                        BiometricLoginSwitch(authViewModel)
                        Spacer(Modifier.height(8.dp))
                        OutlinedButton(
                            onClick = { showDeleteDialog = true },
                            modifier = Modifier.fillMaxWidth(),
                            border = BorderStroke(1.dp, MaterialTheme.colorScheme.error),
                            colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)
                        ) {
                            Text("حذف حسابي")
                        }
                        Spacer(Modifier.height(4.dp))
                        if (onOpenBlocked != null) {
                            TextButton(onClick = onOpenBlocked, modifier = Modifier.fillMaxWidth()) {
                                Text("المحظورون", color = MaterialTheme.colorScheme.primary)
                            }
                        }
                        com.yawmiyati.app.ui.components.PrivacyPolicyLink()
    
                        Spacer(Modifier.height(16.dp))
                    }
                }
            }
        }
    }

    if (showDeleteDialog) {
        DeleteAccountDialog(
            isLoading = deleteState is DeleteAccountState.Loading,
            errorMessage = (deleteState as? DeleteAccountState.Error)?.message,
            onDismiss = {
                authViewModel.resetDeleteState()
                showDeleteDialog = false
            },
            onConfirm = { pwd -> authViewModel.deleteAccount(pwd) }
        )
    }
}

@Composable
private fun DeleteAccountDialog(
    isLoading: Boolean,
    errorMessage: String?,
    onDismiss: () -> Unit,
    onConfirm: (password: String) -> Unit
) {
    var password by remember { mutableStateOf("") }
    var showPassword by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = { if (!isLoading) onDismiss() },
        title = { Text("تأكيد حذف الحساب") },
        text = {
            androidx.compose.foundation.layout.Column(
                verticalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(8.dp)
            ) {
                Text(
                    "سيُحذف حسابك وجميع بياناتك الشخصية نهائياً. تبقى سجلات الأجور والمهام " +
                    "بدون اسم للأغراض المحاسبية. لا يمكن التراجع عن هذا الإجراء.",
                    style = MaterialTheme.typography.bodyMedium
                )
                OutlinedTextField(
                    value = password,
                    onValueChange = { password = it },
                    label = { Text("كلمة المرور للتأكيد") },
                    singleLine = true,
                    visualTransformation = passwordTransformation(showPassword),
                    trailingIcon = { PasswordVisibilityToggle(showPassword) { showPassword = !showPassword } },
                    modifier = Modifier.fillMaxWidth(),
                    enabled = !isLoading
                )
                if (errorMessage != null) {
                    Text(
                        errorMessage,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.error
                    )
                }
            }
        },
        confirmButton = {
            Button(
                onClick = { onConfirm(password) },
                enabled = !isLoading && password.isNotBlank(),
                colors = androidx.compose.material3.ButtonDefaults.buttonColors(
                    containerColor = MaterialTheme.colorScheme.error
                )
            ) {
                if (isLoading) {
                    CircularProgressIndicator(
                        modifier = Modifier.padding(end = 8.dp),
                        strokeWidth = 2.dp,
                        color = MaterialTheme.colorScheme.onError
                    )
                }
                Text("احذف حسابي")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss, enabled = !isLoading) { Text("إلغاء") }
        }
    )
}
