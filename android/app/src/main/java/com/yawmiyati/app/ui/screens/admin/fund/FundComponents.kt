package com.yawmiyati.app.ui.screens.admin.fund

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.horizontalScroll
import com.yawmiyati.app.data.admin.FundTone
import com.yawmiyati.app.ui.screens.admin.AdminBackBar
import com.yawmiyati.app.ui.screens.admin.AdminBadge
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.theme.WathbGoldDark

@Composable
internal fun FundTone.color(): Color = when (this) {
    FundTone.PRIMARY -> MaterialTheme.colorScheme.primary
    FundTone.AMBER -> WathbGoldDark
    FundTone.SECONDARY -> MaterialTheme.colorScheme.secondary
    FundTone.TERTIARY -> MaterialTheme.colorScheme.tertiary
    FundTone.MUTED -> MaterialTheme.colorScheme.onSurfaceVariant
    FundTone.ERROR -> MaterialTheme.colorScheme.error
}

/** A small status label in a [FundTone] (iOS StatusBadge). */
@Composable
internal fun ToneBadge(text: String, tone: FundTone) = AdminBadge(text, tone.color())

/** A full-width button with its spinner while [loading] (iOS LoadingButton). */
@Composable
internal fun FundButton(
    title: String,
    loading: Boolean = false,
    enabled: Boolean = true,
    color: Color? = null,
    onClick: () -> Unit,
) {
    Button(
        onClick = onClick, enabled = enabled && !loading, modifier = Modifier.fillMaxWidth(),
        colors = if (color != null) ButtonDefaults.buttonColors(containerColor = color) else ButtonDefaults.buttonColors()
    ) {
        if (loading) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary)
        else Text(title)
    }
}

/** A form opened above the list (an iOS sheet): the back bar, then the fields, scrolling above the keyboard. */
@Composable
internal fun FundFormScreen(
    title: String,
    onBack: () -> Unit,
    busy: Boolean = false,
    snackbar: SnackbarHostState = remember { SnackbarHostState() },
    content: @Composable ColumnScope.() -> Unit,
) {
    Scaffold(topBar = { AdminBackBar(title, { if (!busy) onBack() }) }, snackbarHost = { SnackbarHost(snackbar) }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).imePadding().verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
            content = content
        )
    }
}

/** A label, a big value and an optional line under it (the tiles of «الأوعية»). */
@Composable
internal fun FundTile(label: String, value: String, sub: String?, modifier: Modifier = Modifier) {
    Card(modifier) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Muted(label)
            Text(value, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.primary)
            if (!sub.isNullOrEmpty()) Muted(sub)
        }
    }
}

/** One choice among a few, as chips (iOS FilterChips and a segmented picker). */
@Composable
internal fun <T> ChoiceChips(options: List<Pair<T, String>>, selection: T, onSelect: (T) -> Unit) {
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEach { (value, label) ->
            FilterChip(selected = selection == value, onClick = { onSelect(value) }, label = { Text(label) })
        }
    }
}

/** A switch with its label (iOS Toggle). */
@Composable
internal fun SwitchRow(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
        Switch(checked = checked, onCheckedChange = onChange)
    }
}

/** A thin bar for a percentage (coverage = pool balance ÷ quorum): full and primary from 100. */
@Composable
internal fun CoverageBar(percent: Int) {
    val fraction = percent.coerceIn(0, 100) / 100f
    Box(
        Modifier.fillMaxWidth().height(8.dp)
            .background(MaterialTheme.colorScheme.outlineVariant, CircleShape)
    ) {
        if (fraction > 0f) {
            Box(
                Modifier.fillMaxWidth(fraction).fillMaxHeight().background(
                    if (percent >= 100) MaterialTheme.colorScheme.primary else Color(0xFFC98A00), CircleShape
                )
            )
        }
    }
}
