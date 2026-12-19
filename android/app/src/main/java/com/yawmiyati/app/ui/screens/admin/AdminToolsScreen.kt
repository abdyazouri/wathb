package com.yawmiyati.app.ui.screens.admin

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.filled.Message
import androidx.compose.material.icons.filled.AccountBalance
import androidx.compose.material.icons.filled.AccountCircle
import androidx.compose.material.icons.filled.Category
import androidx.compose.material.icons.filled.Checklist
import androidx.compose.material.icons.filled.Flag
import androidx.compose.material.icons.filled.Gavel
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.NotificationsActive
import androidx.compose.material.icons.filled.Payments
import androidx.compose.material.icons.filled.ReportProblem
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.ui.theme.WathbTealLight
import com.yawmiyati.app.ui.theme.iconTintOn
import com.yawmiyati.app.viewmodels.AdminTool

/** «أدوات الإدارة»: the admin's tools, every row of iOS in its order. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminToolsScreen(onOpen: (AdminTool) -> Unit) {
    Scaffold(topBar = { TopAppBar(title = { Text("أدوات الإدارة") }) }) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            item { Spacer(Modifier.height(6.dp)) }
            items(AdminTool.entries, key = { it.name }) { tool ->
                AdminToolRow(tool.title, tool.subtitle, tool.icon()) { onOpen(tool) }
            }
            item { Spacer(Modifier.height(16.dp)) }
        }
    }
}

private fun AdminTool.icon(): ImageVector = when (this) {
    AdminTool.INSTITUTIONS -> Icons.Filled.AccountBalance
    AdminTool.FUND -> Icons.Filled.Payments
    AdminTool.CATEGORIES -> Icons.Filled.Category
    AdminTool.APP_ERRORS -> Icons.Filled.Warning
    AdminTool.RESERVE -> Icons.Filled.Lock
    AdminTool.DISPUTES -> Icons.Filled.Gavel
    AdminTool.RECONCILIATION -> Icons.Filled.Checklist
    AdminTool.SUPPORT_PAYMENT_ISSUES -> Icons.Filled.ReportProblem
    AdminTool.ANNOUNCEMENT -> Icons.Filled.NotificationsActive
    AdminTool.SMS -> Icons.AutoMirrored.Filled.Message
    AdminTool.REPORTS -> Icons.Filled.Flag
    AdminTool.ACCOUNT -> Icons.Filled.AccountCircle
}

/** One row of «أدوات الإدارة» (and of its sub-hubs): icon, title, subtitle, chevron. */
@Composable
fun AdminToolRow(title: String, subtitle: String, icon: ImageVector, onClick: () -> Unit) {
    Card(modifier = Modifier.fillMaxWidth().clickable(onClick = onClick)) {
        Row(
            modifier = Modifier.padding(14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            Box(
                modifier = Modifier.size(42.dp).background(WathbTealLight, RoundedCornerShape(12.dp)),
                contentAlignment = Alignment.Center
            ) {
                // The brand teal on the light-teal box; in the dark theme, whose teal does not read on it, dark ink.
                Icon(icon, contentDescription = null, tint = iconTintOn(WathbTealLight, MaterialTheme.colorScheme.primary,
                    MaterialTheme.colorScheme.surface))
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Medium)
                Text(subtitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Icon(
                Icons.AutoMirrored.Filled.KeyboardArrowRight,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}

/** The top bar of a screen opened from «أدوات الإدارة»: its title and «رجوع». */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminBackBar(title: String, onBack: () -> Unit, actions: @Composable androidx.compose.foundation.layout.RowScope.() -> Unit = {}) {
    TopAppBar(
        title = { Text(title) },
        navigationIcon = {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع") }
        },
        actions = actions
    )
}
