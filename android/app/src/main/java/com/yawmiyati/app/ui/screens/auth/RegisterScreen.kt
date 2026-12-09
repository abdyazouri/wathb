package com.yawmiyati.app.ui.screens.auth

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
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
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.activity.compose.BackHandler
import com.yawmiyati.app.data.auth.SmsOtp
import com.yawmiyati.app.viewmodels.AuthUiState
import com.yawmiyati.app.viewmodels.AuthViewModel
import com.yawmiyati.app.viewmodels.PhoneCodeViewModel
import com.yawmiyati.app.viewmodels.canSkipVerification
import androidx.compose.runtime.produceState
import kotlinx.coroutines.delay
import com.yawmiyati.app.ui.components.PhoneCodeStep
import com.yawmiyati.app.ui.components.extractPhoneCode
import com.yawmiyati.app.ui.components.passwordTransformation
import com.yawmiyati.app.ui.components.PasswordVisibilityToggle
import com.yawmiyati.app.ui.components.rememberSmsCodeConsent

@Composable
fun RegisterScreen(
    consentVersion: Int,
    onRegisterSuccess: (role: String) -> Unit,
    onNavigateToLogin: () -> Unit,
    viewModel: AuthViewModel = viewModel()
) {
    val uiState by viewModel.uiState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }

    var selectedRole by remember { mutableStateOf("WORKER") }
    var phone by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var showPassword by remember { mutableStateOf(false) }
    var fullName by remember { mutableStateOf("") }
    var legalName by remember { mutableStateOf("") }
    var contactName by remember { mutableStateOf("") }
    var contactPhone by remember { mutableStateOf("") }

    // SMS code before registering (only when app/config/ has sms_otp_enabled; otherwise unchanged).
    val smsOtp by SmsOtp.enabled.collectAsState()
    val verificationRequired by SmsOtp.phoneVerificationRequired.collectAsState()
    val codeViewModel: PhoneCodeViewModel = viewModel(key = "register_phone_code")
    val codeState by codeViewModel.state.collectAsState()
    // Not rememberSaveable: the code must not be written to saved instance state.
    var code by remember { mutableStateOf("") }
    val startSmsConsent: () -> Unit =
        if (smsOtp) rememberSmsCodeConsent(::extractPhoneCode) { code = it } else ({})
    val showCodeStep = smsOtp && codeState.codeSent
    // Ticks while the code step is open, for «المتابعة دون تأكيد الرقم» after 2 minutes.
    val now by produceState(System.currentTimeMillis(), showCodeStep) {
        while (showCodeStep) {
            value = System.currentTimeMillis()
            delay(1_000)
        }
    }
    val onCodeStepMillis = codeState.codeStepSinceMillis?.let { now - it } ?: 0L

    fun register(phoneToken: String?) {
        if (selectedRole == "WORKER") {
            viewModel.registerWorker(phone, password, fullName, consentVersion, phoneToken)
        } else {
            viewModel.registerBusiness(
                phone, password, legalName, contactName, contactPhone, consentVersion, phoneToken
            )
        }
    }

    fun sendCode() {
        code = ""
        startSmsConsent()
        codeViewModel.send(phone, PhoneCodeViewModel.REGISTER)
    }

    fun submit() {
        if (!smsOtp) return register(null)
        viewModel.registrationProblem(selectedRole, phone, password, fullName, legalName, contactName, contactPhone)
            ?.let { return viewModel.showError(it) }
        // A code already confirmed for this same phone is reused (e.g. after a weak-password refusal).
        val token = codeViewModel.validToken(phone)
        if (token != null) register(token) else sendCode()
    }

    BackHandler(enabled = showCodeStep) { codeViewModel.backToForm() }

    LaunchedEffect(uiState) {
        when (val state = uiState) {
            is AuthUiState.Success -> {
                viewModel.resetState()
                onRegisterSuccess(state.user.role)
            }
            is AuthUiState.Error -> {
                if (state.phoneTokenRejected) codeViewModel.forgetToken()
                snackbarHostState.showSnackbar(state.message)
                viewModel.resetState()
            }
            else -> {}
        }
    }

    Scaffold(snackbarHost = { SnackbarHost(snackbarHostState) }) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(horizontal = 24.dp)
                .imePadding()
                .verticalScroll(rememberScrollState()),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Top
        ) {
            Spacer(Modifier.height(40.dp))

            Text(
                text = if (showCodeStep) "تأكيد رقم الهاتف" else "إنشاء حساب",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.primary
            )

            Spacer(Modifier.height(24.dp))

            if (showCodeStep) {
                PhoneCodeStep(
                    state = codeState,
                    code = code,
                    phone = phone.trim(),
                    confirmLabel = "تأكيد وإنشاء الحساب",
                    onCodeChange = { code = it; codeViewModel.clearError() },
                    onConfirm = {
                        codeViewModel.verify(phone, PhoneCodeViewModel.REGISTER, code) { token ->
                            code = ""
                            register(token)
                        }
                    },
                    onResend = ::sendCode,
                    onChangePhone = codeViewModel::backToForm,
                )
                if (canSkipVerification(verificationRequired, codeState.sendFailed, onCodeStepMillis)) {
                    TextButton(
                        onClick = { codeViewModel.backToForm(); register(null) },
                        enabled = !codeState.busy && uiState !is AuthUiState.Loading,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text("المتابعة دون تأكيد الرقم", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                Spacer(Modifier.height(24.dp))
            } else {
                Text(
                    text = "نوع الحساب",
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.fillMaxWidth()
                )
                Spacer(Modifier.height(8.dp))
                Row(
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    FilterChip(
                        selected = selectedRole == "WORKER",
                        onClick = { selectedRole = "WORKER" },
                        label = { Text("عامل") }
                    )
                    FilterChip(
                        selected = selectedRole == "BUSINESS",
                        onClick = { selectedRole = "BUSINESS" },
                        label = { Text("منشأة") }
                    )
                }

                Spacer(Modifier.height(16.dp))

                OutlinedTextField(
                    value = phone,
                    onValueChange = { phone = it; codeViewModel.clearError() },
                    label = { Text("رقم الهاتف") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(
                        keyboardType = KeyboardType.Phone,
                        imeAction = ImeAction.Next
                    ),
                    modifier = Modifier.fillMaxWidth()
                )

                Spacer(Modifier.height(12.dp))

                OutlinedTextField(
                    value = password,
                    onValueChange = { password = it },
                    label = { Text("كلمة المرور") },
                    singleLine = true,
                    visualTransformation = passwordTransformation(showPassword),
                    trailingIcon = { PasswordVisibilityToggle(showPassword) { showPassword = !showPassword } },
                    keyboardOptions = KeyboardOptions(
                        keyboardType = KeyboardType.Password,
                        imeAction = ImeAction.Next
                    ),
                    modifier = Modifier.fillMaxWidth()
                )

                Spacer(Modifier.height(12.dp))

                if (selectedRole == "WORKER") {
                    OutlinedTextField(
                        value = fullName,
                        onValueChange = { fullName = it },
                        label = { Text("الاسم الكامل") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                        modifier = Modifier.fillMaxWidth()
                    )
                } else {
                    OutlinedTextField(
                        value = legalName,
                        onValueChange = { legalName = it },
                        label = { Text("الاسم التجاري الرسمي") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
                        modifier = Modifier.fillMaxWidth()
                    )
                    Spacer(Modifier.height(12.dp))
                    OutlinedTextField(
                        value = contactName,
                        onValueChange = { contactName = it },
                        label = { Text("اسم جهة الاتصال") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
                        modifier = Modifier.fillMaxWidth()
                    )
                    Spacer(Modifier.height(12.dp))
                    OutlinedTextField(
                        value = contactPhone,
                        onValueChange = { contactPhone = it },
                        label = { Text("هاتف جهة الاتصال") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(
                            keyboardType = KeyboardType.Phone,
                            imeAction = ImeAction.Done
                        ),
                        modifier = Modifier.fillMaxWidth()
                    )
                }

                Spacer(Modifier.height(24.dp))

                // Sending the SMS code failed (registered phone, too many codes, sending failure …).
                if (smsOtp) codeState.error?.let {
                    Text(
                        it,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.error,
                        modifier = Modifier.fillMaxWidth()
                    )
                    Spacer(Modifier.height(8.dp))
                }

                Button(
                    onClick = ::submit,
                    enabled = uiState !is AuthUiState.Loading && !codeState.busy,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    if (uiState is AuthUiState.Loading || codeState.busy) {
                        CircularProgressIndicator(
                            modifier = Modifier.height(20.dp),
                            strokeWidth = 2.dp,
                            color = MaterialTheme.colorScheme.onPrimary
                        )
                    } else {
                        Text("تسجيل", style = MaterialTheme.typography.labelLarge)
                    }
                }
                // Sending the code failed (and the server does not require one): register without it.
                if (smsOtp && canSkipVerification(verificationRequired, codeState.sendFailed, 0L)) {
                    TextButton(
                        onClick = { codeViewModel.clearError(); register(null) },
                        enabled = uiState !is AuthUiState.Loading && !codeState.busy,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text("المتابعة دون تأكيد الرقم", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }

                Spacer(Modifier.height(16.dp))

                TextButton(onClick = onNavigateToLogin) {
                    Text(
                        "لديك حساب بالفعل؟ سجّل الدخول",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.primary
                    )
                }

                Spacer(Modifier.height(24.dp))
            }
        }
    }
}
