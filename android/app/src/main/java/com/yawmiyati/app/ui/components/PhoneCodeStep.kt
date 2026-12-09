package com.yawmiyati.app.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.auth.SmsOtp
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.viewmodels.PHONE_CODE_LENGTH
import com.yawmiyati.app.viewmodels.PhoneCodeState
import com.yawmiyati.app.viewmodels.PhoneCodeViewModel
import com.yawmiyati.app.viewmodels.sanitizePhoneCode
import kotlinx.coroutines.delay

/** Theme-aware field colours (teal in light mode, the lighter teal in dark mode). */
@Composable
fun wathbFieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = MaterialTheme.colorScheme.primary,
    focusedLabelColor = MaterialTheme.colorScheme.primary,
    cursorColor = MaterialTheme.colorScheme.primary,
)

/**
 * The code step shared by registration, «نسيت كلمة السر؟» and «تأكيد رقمي»: the 6-digit field
 * (filled by the SMS User Consent prompt when the user allows it), confirm, and «إعادة إرسال الرمز»
 * with its countdown. The caller owns [code] (never saved to instance state) and starts the
 * consent listener in [onResend] before asking for a new code.
 */
@Composable
fun PhoneCodeStep(
    state: PhoneCodeState,
    code: String,
    onCodeChange: (String) -> Unit,
    onConfirm: () -> Unit,
    onResend: () -> Unit,
    modifier: Modifier = Modifier,
    phone: String? = null,
    confirmLabel: String = "تأكيد",
    onChangePhone: (() -> Unit)? = null,
) {
    val now by produceState(System.currentTimeMillis(), state.resendAtMillis) {
        while (true) {
            value = System.currentTimeMillis()
            delay(1_000)
        }
    }
    val waitSeconds = state.resendAtMillis?.let { ((it - now + 999) / 1000).coerceAtLeast(0) } ?: 0L

    Column(modifier = modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(
            text = if (phone.isNullOrBlank()) "اكتب الرمز المكوّن من ٦ أرقام الذي وصلك في رسالة نصية."
            else "اكتب الرمز المكوّن من ٦ أرقام الذي أرسلناه إلى ⁨$phone⁩.",
            style = MaterialTheme.typography.bodyLarge,
            color = MaterialTheme.colorScheme.onSurface,
        )
        state.notice?.let {
            Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        OutlinedTextField(
            value = code,
            onValueChange = { onCodeChange(sanitizePhoneCode(it)) },
            label = { Text("رمز التأكيد") },
            supportingText = { Text("يُملأ تلقائيًا عند وصول الرسالة إن وافقت، أو اكتبه بنفسك.") },
            singleLine = true,
            isError = state.error != null,
            textStyle = TextStyle(
                fontSize = 22.sp, letterSpacing = 6.sp,
                textAlign = TextAlign.Center, textDirection = TextDirection.Ltr,
            ),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword, imeAction = ImeAction.Done),
            colors = wathbFieldColors(),
            modifier = Modifier.fillMaxWidth(),
        )
        state.error?.let {
            Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error)
        }
        Button(
            onClick = onConfirm,
            enabled = !state.busy && code.length == PHONE_CODE_LENGTH,
            modifier = Modifier.fillMaxWidth().height(52.dp),
        ) {
            if (state.busy) {
                CircularProgressIndicator(
                    modifier = Modifier.size(20.dp), strokeWidth = 2.dp,
                    color = MaterialTheme.colorScheme.onPrimary,
                )
            } else {
                Text(confirmLabel, style = MaterialTheme.typography.labelLarge)
            }
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextButton(onClick = onResend, enabled = !state.busy && waitSeconds == 0L) {
                Text(
                    when {
                        waitSeconds > 0 -> "إعادة إرسال الرمز بعد ${waitSeconds.toInt().toArabic()} ثانية"
                        state.codeSent -> "إعادة إرسال الرمز"
                        else -> "إرسال الرمز"
                    }
                )
            }
            if (onChangePhone != null) {
                TextButton(onClick = onChangePhone, enabled = !state.busy) { Text("تغيير الرقم") }
            }
        }
    }
}

/**
 * Profile: «رقم مؤكَّد» when the account's phone is confirmed, otherwise «تأكيد رقمي»
 * (auth/phone/me/send-code/ then me/verify/). Shows nothing while sms_otp_enabled is false.
 */
@Composable
fun PhoneVerificationSection(
    modifier: Modifier = Modifier,
    onVerified: () -> Unit = {},
) {
    val smsOtp by SmsOtp.enabled.collectAsState()
    if (!smsOtp) return
    val viewModel: PhoneCodeViewModel = viewModel(key = "my_phone_verification")
    val state by viewModel.state.collectAsState()
    var dialogOpen by remember { mutableStateOf(false) }
    // Not rememberSaveable: the code must not be written to saved instance state.
    var code by remember { mutableStateOf("") }
    val startSmsConsent = rememberSmsCodeConsent(::extractPhoneCode) { code = it }
    val sendAndListen = { code = ""; startSmsConsent(); viewModel.sendMine() }

    LaunchedEffect(Unit) { viewModel.loadMyPhone() }

    when (state.phoneVerified) {
        true -> Row(modifier = modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Icon(
                Icons.Filled.CheckCircle, contentDescription = null,
                tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(18.dp),
            )
            Text(
                "رقم مؤكَّد",
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.primary,
                modifier = Modifier.padding(start = 6.dp),
            )
        }
        false -> Row(modifier = modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text("رقمك غير مؤكَّد", style = MaterialTheme.typography.bodyLarge)
                Text(
                    "أكّده برمز يصلك في رسالة نصية",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            OutlinedButton(onClick = {
                dialogOpen = true
                if (!state.codeSent) sendAndListen()
            }) { Text("تأكيد رقمي") }
        }
        null -> {}
    }

    if (dialogOpen && state.phoneVerified == false) {
        val close = { dialogOpen = false; viewModel.clearError() }
        AlertDialog(
            onDismissRequest = { if (!state.busy) close() },
            title = { Text("تأكيد رقمي") },
            text = {
                PhoneCodeStep(
                    state = state,
                    code = code,
                    onCodeChange = { code = it; viewModel.clearError() },
                    onConfirm = { viewModel.verifyMine(code) { code = ""; dialogOpen = false; onVerified() } },
                    onResend = sendAndListen,
                )
            },
            confirmButton = {},
            dismissButton = { TextButton(onClick = close, enabled = !state.busy) { Text("إغلاق") } },
        )
    }
}
