package com.yawmiyati.app.ui.screens.admin

import android.content.ClipData
import android.content.ClipDescription
import android.content.ClipboardManager
import android.content.Context
import android.os.Build
import android.os.PersistableBundle
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material.icons.filled.LockReset
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.yawmiyati.app.data.admin.AdminResult
import kotlinx.coroutines.launch

/**
 * «إعادة تعيين كلمة المرور»: confirm → the server's temporary password, shown once with a copy
 * button. It is never stored or logged; the user must choose a new one at next sign-in.
 */
@Composable
fun AdminPasswordResetButton(
    accountLabel: String,
    modifier: Modifier = Modifier,
    reset: suspend () -> AdminResult<String>
) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var confirming by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var password by remember { mutableStateOf<String?>(null) }
    var error by remember { mutableStateOf<String?>(null) }

    OutlinedButton(onClick = { error = null; confirming = true }, enabled = !busy, modifier = modifier.fillMaxWidth()) {
        Icon(Icons.Filled.LockReset, contentDescription = null)
        Text("  إعادة تعيين كلمة المرور")
    }
    error?.let { message ->
        AlertDialog(
            onDismissRequest = { error = null },
            title = { Text("تعذّرت إعادة التعيين") },
            text = { Text(message) },
            confirmButton = { TextButton(onClick = { error = null }) { Text("حسنًا") } }
        )
    }

    if (confirming) {
        AlertDialog(
            onDismissRequest = { confirming = false },
            title = { Text("إعادة تعيين كلمة المرور") },
            text = {
                Text("سيُسجَّل خروج $accountLabel من كل أجهزته، وتظهر لك كلمة مرور مؤقتة مرة واحدة يغيّرها عند أول دخول. " +
                    "تأكد من هويته قبل المتابعة.")
            },
            confirmButton = {
                TextButton(onClick = {
                    confirming = false
                    busy = true
                    scope.launch {
                        when (val r = reset()) {
                            is AdminResult.Success -> password = r.data
                            is AdminResult.Error -> error = r.message
                        }
                        busy = false
                    }
                }) { Text("إعادة التعيين", color = MaterialTheme.colorScheme.error) }
            },
            dismissButton = { TextButton(onClick = { confirming = false }) { Text("إلغاء") } }
        )
    }

    password?.let { temp ->
        var copied by remember(temp) { mutableStateOf(false) }
        AlertDialog(
            onDismissRequest = {},
            title = { Text("كلمة المرور المؤقتة") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    SelectionContainer {
                        Text(temp, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, fontSize = 26.sp)
                    }
                    Text("أعطها لصاحب الحساب بعد التأكد من هويته. لن تظهر مرة أخرى.")
                    OutlinedButton(onClick = { copySensitive(context, temp); copied = true }) {
                        Icon(if (copied) Icons.Filled.Check else Icons.Filled.ContentCopy, contentDescription = null)
                        Text(if (copied) "  تم النسخ" else "  نسخ")
                    }
                }
            },
            confirmButton = { TextButton(onClick = { password = null }) { Text("تم") } }
        )
    }
}

/** Copies without showing the text in the clipboard preview (Android 13+ marks it sensitive). */
private fun copySensitive(context: Context, text: String) {
    val clip = ClipData.newPlainText("كلمة مرور مؤقتة", text)
    if (Build.VERSION.SDK_INT >= 33) {
        clip.description.extras = PersistableBundle().apply { putBoolean(ClipDescription.EXTRA_IS_SENSITIVE, true) }
    }
    context.getSystemService(ClipboardManager::class.java).setPrimaryClip(clip)
}
