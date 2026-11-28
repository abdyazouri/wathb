package com.yawmiyati.app.ui.screens.auth

import android.app.Activity
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.ui.components.PasswordVisibilityToggle
import com.yawmiyati.app.ui.components.passwordTransformation
import com.yawmiyati.app.ui.theme.WathbDeepTeal
import com.yawmiyati.app.viewmodels.ChangePasswordRules
import com.yawmiyati.app.viewmodels.ChangePasswordState
import com.yawmiyati.app.viewmodels.ChangePasswordViewModel

/**
 * «اختر كلمة مرور جديدة» after an admin reset. Nothing else opens until it is done (the server
 * refuses everything else too); the only way out is signing out.
 */
@Composable
fun ChangePasswordScreen(
    onChanged: () -> Unit,
    onLoggedOut: () -> Unit,
    viewModel: ChangePasswordViewModel = viewModel()
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current
    // The temporary password typed at sign-in, if still in memory; otherwise the user types it.
    val remembered = remember(state) { viewModel.rememberedTemporary }
    var current by rememberSaveable { mutableStateOf("") }
    var new by rememberSaveable { mutableStateOf("") }
    var confirm by rememberSaveable { mutableStateOf("") }
    var show by remember { mutableStateOf(false) }

    BackHandler { (context as? Activity)?.moveTaskToBack(true) }
    LaunchedEffect(state) { if (state is ChangePasswordState.Done) onChanged() }

    val loading = state is ChangePasswordState.Loading
    val fieldColors = OutlinedTextFieldDefaults.colors(
        focusedBorderColor = WathbDeepTeal, focusedLabelColor = WathbDeepTeal, cursorColor = WathbDeepTeal
    )

    Scaffold { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 24.dp, vertical = 32.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            Text("اختر كلمة مرور جديدة", style = MaterialTheme.typography.titleLarge, color = WathbDeepTeal)
            Text(
                "أعطاك فريق وَثْب كلمة مرور مؤقتة. اختر كلمة مرور جديدة خاصة بك لتكمل.",
                style = MaterialTheme.typography.bodyLarge
            )
            if (remembered == null) {
                OutlinedTextField(
                    value = current, onValueChange = { current = it },
                    label = { Text("كلمة المرور المؤقتة") }, singleLine = true,
                    visualTransformation = passwordTransformation(show),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Next),
                    colors = fieldColors, modifier = Modifier.fillMaxWidth()
                )
            }
            OutlinedTextField(
                value = new, onValueChange = { new = it },
                label = { Text("كلمة المرور الجديدة") }, singleLine = true,
                supportingText = { Text("${ChangePasswordRules.MIN_LENGTH} أحرف على الأقل، وليست أرقامًا فقط") },
                visualTransformation = passwordTransformation(show),
                trailingIcon = { PasswordVisibilityToggle(show) { show = !show } },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Next),
                colors = fieldColors, modifier = Modifier.fillMaxWidth()
            )
            OutlinedTextField(
                value = confirm, onValueChange = { confirm = it },
                label = { Text("أعد كتابة كلمة المرور الجديدة") }, singleLine = true,
                visualTransformation = passwordTransformation(show),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
                colors = fieldColors, modifier = Modifier.fillMaxWidth()
            )
            (state as? ChangePasswordState.Error)?.let {
                Text(it.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
            }
            Button(
                onClick = { viewModel.submit(remembered ?: current, new, confirm) },
                enabled = !loading,
                colors = ButtonDefaults.buttonColors(containerColor = WathbDeepTeal),
                modifier = Modifier.fillMaxWidth().height(52.dp)
            ) {
                if (loading) CircularProgressIndicator(modifier = Modifier.height(20.dp), strokeWidth = 2.dp, color = Color.White)
                else Text("حفظ كلمة المرور", color = Color.White)
            }
            TextButton(onClick = { viewModel.logout(onLoggedOut) }, enabled = !loading, modifier = Modifier.fillMaxWidth()) {
                Text("تسجيل الخروج")
            }
        }
    }
}
