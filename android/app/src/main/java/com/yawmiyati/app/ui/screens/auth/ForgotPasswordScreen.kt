package com.yawmiyati.app.ui.screens.auth

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.ui.components.PasswordVisibilityToggle
import com.yawmiyati.app.ui.components.PhoneCodeStep
import com.yawmiyati.app.ui.components.extractPhoneCode
import com.yawmiyati.app.ui.components.passwordTransformation
import com.yawmiyati.app.ui.components.rememberSmsCodeConsent
import com.yawmiyati.app.ui.components.wathbFieldColors
import com.yawmiyati.app.viewmodels.ChangePasswordRules
import com.yawmiyati.app.viewmodels.PhoneCodeViewModel

/**
 * «نسيت كلمة السر؟» by SMS (only reachable when sms_otp_enabled): phone → 6-digit code
 * (RESET_PASSWORD) → the new password twice → back to sign-in with the server's message.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ForgotPasswordScreen(
    onDone: (message: String) -> Unit,
    onBack: () -> Unit,
    viewModel: PhoneCodeViewModel = viewModel(),
) {
    val state by viewModel.state.collectAsState()
    var phone by rememberSaveable { mutableStateOf("") }
    // Not rememberSaveable: the code and passwords must not be written to saved instance state.
    var code by remember { mutableStateOf("") }
    var newPassword by remember { mutableStateOf("") }
    var confirm by remember { mutableStateOf("") }
    var show by remember { mutableStateOf(false) }
    val startSmsConsent = rememberSmsCodeConsent(::extractPhoneCode) { code = it }
    val sendAndListen = {
        code = ""
        startSmsConsent()
        viewModel.send(phone, PhoneCodeViewModel.RESET_PASSWORD)
    }

    val passwordStep = state.phoneToken != null
    val codeStep = !passwordStep && state.codeSent

    LaunchedEffect(state.resetDone) { state.resetDone?.let(onDone) }
    BackHandler {
        when {
            state.busy -> {}
            passwordStep -> { newPassword = ""; confirm = ""; viewModel.forgetToken() }
            codeStep -> viewModel.backToForm()
            else -> onBack()
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("استعادة كلمة المرور") },
                navigationIcon = {
                    IconButton(onClick = onBack, enabled = !state.busy) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع")
                    }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 24.dp, vertical = 24.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            when {
                passwordStep -> {
                    Text("اختر كلمة مرور جديدة", style = MaterialTheme.typography.titleLarge,
                        color = MaterialTheme.colorScheme.primary)
                    Text("تمّ تأكيد رقمك. اكتب كلمة المرور الجديدة مرتين.", style = MaterialTheme.typography.bodyLarge)
                    OutlinedTextField(
                        value = newPassword, onValueChange = { newPassword = it; viewModel.clearError() },
                        label = { Text("كلمة المرور الجديدة") }, singleLine = true,
                        supportingText = { Text("${ChangePasswordRules.MIN_LENGTH} أحرف على الأقل، وليست أرقامًا فقط") },
                        visualTransformation = passwordTransformation(show),
                        trailingIcon = { PasswordVisibilityToggle(show) { show = !show } },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Next),
                        colors = wathbFieldColors(), modifier = Modifier.fillMaxWidth()
                    )
                    OutlinedTextField(
                        value = confirm, onValueChange = { confirm = it; viewModel.clearError() },
                        label = { Text("أعد كتابة كلمة المرور الجديدة") }, singleLine = true,
                        isError = confirm.isNotEmpty() && confirm != newPassword,
                        visualTransformation = passwordTransformation(show),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
                        colors = wathbFieldColors(), modifier = Modifier.fillMaxWidth()
                    )
                    ErrorLine(state.error)
                    Button(
                        onClick = { viewModel.resetPassword(phone, newPassword, confirm) },
                        enabled = !state.busy && newPassword.isNotEmpty() && confirm.isNotEmpty(),
                        modifier = Modifier.fillMaxWidth().height(52.dp)
                    ) {
                        if (state.busy) Spinner() else Text("حفظ كلمة المرور", style = MaterialTheme.typography.labelLarge)
                    }
                }

                codeStep -> {
                    Text("أدخل الرمز", style = MaterialTheme.typography.titleLarge,
                        color = MaterialTheme.colorScheme.primary)
                    PhoneCodeStep(
                        state = state,
                        code = code,
                        phone = phone.trim(),
                        onCodeChange = { code = it; viewModel.clearError() },
                        onConfirm = {
                            viewModel.verify(phone, PhoneCodeViewModel.RESET_PASSWORD, code) { code = "" }
                        },
                        onResend = sendAndListen,
                        onChangePhone = viewModel::backToForm,
                    )
                }

                else -> {
                    Text("نسيت كلمة السر؟", style = MaterialTheme.typography.titleLarge,
                        color = MaterialTheme.colorScheme.primary)
                    Text(
                        "اكتب رقم هاتفك المسجّل في وَثْب، وسنرسل إليه رمزاً في رسالة نصية لتختار كلمة مرور جديدة.",
                        style = MaterialTheme.typography.bodyLarge
                    )
                    OutlinedTextField(
                        value = phone, onValueChange = { phone = it; viewModel.clearError() },
                        label = { Text("رقم الهاتف") }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone, imeAction = ImeAction.Done),
                        colors = wathbFieldColors(), modifier = Modifier.fillMaxWidth()
                    )
                    ErrorLine(state.error)
                    Button(
                        onClick = sendAndListen,
                        enabled = !state.busy && phone.isNotBlank(),
                        modifier = Modifier.fillMaxWidth().height(52.dp)
                    ) {
                        if (state.busy) Spinner() else Text("إرسال الرمز", style = MaterialTheme.typography.labelLarge)
                    }
                }
            }
        }
    }
}

@Composable
private fun ErrorLine(message: String?) {
    message?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium) }
}

@Composable
private fun Spinner() {
    CircularProgressIndicator(
        modifier = Modifier.size(20.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary
    )
}
