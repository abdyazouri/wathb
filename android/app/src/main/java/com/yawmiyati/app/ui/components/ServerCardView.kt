package com.yawmiyati.app.ui.components

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.data.api.ServerCard
import com.yawmiyati.app.data.payments.ServerLinks

/**
 * The server's payment card (iOS ServerCardView), in its order: the title and its status, the lines (each with a copy
 * button when the server gives what to copy), the note, the button, the refresh. The QR the iPhone draws (the demo's
 * preview card only) is left out: drawing one needs a library the app does not have.
 */
@Composable
fun ServerCardView(card: ServerCard, onRefresh: (() -> Unit)? = null) {
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(card.title, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold)
                card.statusDisplay?.takeIf { it.isNotBlank() }?.let { status ->
                    Surface(color = MaterialTheme.colorScheme.secondary.copy(alpha = 0.12f), shape = MaterialTheme.shapes.small) {
                        Text(status, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.secondary,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp))
                    }
                }
            }
            card.lines.forEach { line ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(line.label, style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(line.value, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
                    }
                    line.copy?.takeIf { it.isNotEmpty() }?.let { copy ->
                        Spacer(Modifier.width(8.dp))
                        IconButton(onClick = {
                            clipboard.setText(AnnotatedString(copy))
                            Toast.makeText(context, "نُسخ: ${ServerLinks.ltr(copy)}", Toast.LENGTH_SHORT).show()
                        }) { Icon(Icons.Filled.ContentCopy, contentDescription = "نسخ ${line.label}") }
                    }
                }
            }
            card.note?.takeIf { it.isNotBlank() }?.let {
                Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            card.button?.let { link ->
                ServerLinks.target(link.url)?.let { target ->
                    Button(onClick = { openServerLink(context, target) }, modifier = Modifier.fillMaxWidth()) {
                        Text(link.label)
                    }
                }
            }
            card.refreshLabel?.takeIf { it.isNotBlank() && onRefresh != null }?.let { label ->
                OutlinedButton(onClick = { onRefresh?.invoke() }, modifier = Modifier.fillMaxWidth()) { Text(label) }
            }
        }
    }
}

/** Opens a link the server sent: the dialer with the code ready for tel:, else the browser or its app. */
fun openServerLink(context: Context, target: ServerLinks.Target) {
    val action = if (target.kind == ServerLinks.Kind.DIAL) Intent.ACTION_DIAL else Intent.ACTION_VIEW
    try {
        context.startActivity(Intent(action, Uri.parse(target.uri)))
    } catch (_: ActivityNotFoundException) {
        Toast.makeText(context, "لا يوجد على هذا الجهاز تطبيق يفتح هذا الرابط.", Toast.LENGTH_LONG).show()
    }
}
