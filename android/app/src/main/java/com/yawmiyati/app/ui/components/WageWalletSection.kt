package com.yawmiyati.app.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Switch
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
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.auth.WageWalletChoice
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.WageWalletViewModel
import com.yawmiyati.app.viewmodels.sanitizePhoneCode
import com.yawmiyati.app.viewmodels.wageWalletRequest
import com.yawmiyati.app.viewmodels.wageWalletSummary

/**
 * Worker profile: «محفظة استلام الأجر» (workers/wage-wallet/). Shows nothing while app/config/ has
 * wage_wallet_choice_enabled false. A change applies to the work accepted after it, and is confirmed with an SMS code
 * to the registered number (or the current password when the server says so).
 */
@Composable
fun WageWalletSection(modifier: Modifier = Modifier) {
    val enabled by WageWalletChoice.enabled.collectAsState()
    if (!enabled) return
    val viewModel: WageWalletViewModel = viewModel(key = "wage_wallet")
    val state by viewModel.state.collectAsState()
    var dialogOpen by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { viewModel.load() }
    val wallet = state.wallet ?: return

    Row(modifier = modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(modifier = Modifier.weight(1f)) {
            Text("محفظة استلام الأجر", style = MaterialTheme.typography.bodyLarge)
            Text(
                wageWalletSummary(wallet) { it.toLocalPhone() },
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        OutlinedButton(onClick = { viewModel.reset(); dialogOpen = true }) { Text("تغيير") }
    }

    if (dialogOpen) {
        // Not rememberSaveable: the code and the password must not be written to saved instance state.
        var provider by remember { mutableStateOf(wallet.provider) }
        var useRegistered by remember { mutableStateOf(wallet.usesRegisteredPhone) }
        var number by remember { mutableStateOf(if (wallet.usesRegisteredPhone) "" else wallet.wallet.toLocalPhone()) }
        var code by remember { mutableStateOf("") }
        var password by remember { mutableStateOf("") }
        var passwordVisible by remember { mutableStateOf(false) }
        val sms = wallet.verification == "sms"
        LaunchedEffect(state.saved) { if (state.saved) dialogOpen = false }
        AlertDialog(
            onDismissRequest = { if (!state.busy) dialogOpen = false },
            title = { Text("محفظة استلام الأجر") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        "تُحوَّل إليها أجور فرص العمل التي تقبلها بعد التغيير. ما قبلته من قبل يبقى على محفظته.",
                        style = MaterialTheme.typography.bodySmall,
                    )
                    wallet.providers.forEach { option ->
                        Row(
                            Modifier.fillMaxWidth().selectable(selected = provider == option.value) {
                                provider = option.value
                            },
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            RadioButton(selected = provider == option.value, onClick = { provider = option.value })
                            Text(option.name)
                        }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("رقمي المسجّل", modifier = Modifier.weight(1f))
                        Switch(checked = useRegistered, onCheckedChange = { useRegistered = it })
                    }
                    if (!useRegistered) {
                        OutlinedTextField(
                            value = number,
                            onValueChange = { number = it.take(16) },
                            label = { Text("رقم الجوال في المحفظة") },
                            singleLine = true,
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                            textStyle = latinFieldTextStyle(),
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                    if (sms) {
                        if (!state.codeSent) {
                            OutlinedButton(onClick = { viewModel.sendCode() }, enabled = !state.busy) {
                                Text("أرسل رمزًا إلى رقمي")
                            }
                        } else {
                            OutlinedTextField(
                                value = code,
                                onValueChange = { code = sanitizePhoneCode(it) },
                                label = { Text("الرمز من الرسالة") },
                                singleLine = true,
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                                textStyle = latinFieldTextStyle(),
                                modifier = Modifier.fillMaxWidth(),
                            )
                            TextButton(onClick = { code = ""; viewModel.sendCode() }, enabled = !state.busy) {
                                Text("إعادة إرسال الرمز")
                            }
                        }
                    } else {
                        OutlinedTextField(
                            value = password,
                            onValueChange = { password = it },
                            label = { Text("كلمة المرور الحالية") },
                            singleLine = true,
                            visualTransformation = passwordTransformation(passwordVisible),
                            trailingIcon = { PasswordVisibilityToggle(passwordVisible) { passwordVisible = !passwordVisible } },
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                    state.error?.let {
                        Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                    }
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        viewModel.save(wageWalletRequest(provider, useRegistered, number, wallet.verification, code, password))
                    },
                    enabled = !state.busy && (useRegistered || number.isNotBlank()) &&
                        (if (sms) code.length == 6 else password.isNotEmpty()),
                ) { Text("حفظ") }
            },
            dismissButton = { TextButton(onClick = { dialogOpen = false }, enabled = !state.busy) { Text("إلغاء") } },
            modifier = Modifier.padding(0.dp),
        )
    }
}
