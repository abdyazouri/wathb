package com.yawmiyati.app.ui.screens.admin

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ExitToApp
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.auth.PhoneCodeRepository
import com.yawmiyati.app.ui.components.BiometricLoginSwitch
import com.yawmiyati.app.ui.components.PrivacyPolicyLink
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.AuthViewModel

/** «حسابي» for the admin: the signed-in phone, the fingerprint/face login and «تسجيل الخروج» (no «حذف حسابي»). */
@Composable
fun AdminAccountScreen(
    onBack: () -> Unit,
    onLogout: () -> Unit,
    authViewModel: AuthViewModel = viewModel(),
) {
    var phone by rememberSaveable { mutableStateOf<String?>(null) }
    LaunchedEffect(Unit) { if (phone == null) phone = PhoneCodeRepository().me()?.phone }

    Scaffold(topBar = { AdminBackBar("حسابي", onBack) }) { padding ->
        Column(
            modifier = Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            phone?.let {
                Text(
                    "الهاتف: ${it.toLocalPhone()}",
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            BiometricLoginSwitch(authViewModel)
            OutlinedButton(
                onClick = { authViewModel.logout(); onLogout() },
                modifier = Modifier.fillMaxWidth(),
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.error),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)
            ) {
                Icon(Icons.AutoMirrored.Filled.ExitToApp, null, modifier = Modifier.padding(end = 8.dp))
                Text("تسجيل الخروج")
            }
            PrivacyPolicyLink()
        }
    }
}
