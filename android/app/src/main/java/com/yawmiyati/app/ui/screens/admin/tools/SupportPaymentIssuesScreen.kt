package com.yawmiyati.app.ui.screens.admin.tools

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.admin.SupportPaymentIssueRules
import com.yawmiyati.app.data.api.SupportPaymentIssue
import com.yawmiyati.app.ui.screens.admin.AdminBadge
import com.yawmiyati.app.ui.screens.admin.NoteBox
import com.yawmiyati.app.ui.screens.admin.reserve.EmptyLine
import com.yawmiyati.app.ui.screens.admin.reserve.Muted
import com.yawmiyati.app.ui.screens.admin.reserve.NotesDialog
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveScaffold
import com.yawmiyati.app.ui.screens.admin.reserve.SectionHeading
import com.yawmiyati.app.ui.theme.WathbTealLight
import com.yawmiyati.app.viewmodels.AdminSupportPaymentIssuesViewModel

/**
 * «مشاكل دفعات الدعم» (iOS SupportPaymentIssuesView): the support payments a business said it did not receive
 * (backend programmes/api.py). Open reports first; «إغلاق البلاغ» asks for a note and closes the report only, never
 * the payment record.
 */
@Composable
fun SupportPaymentIssuesScreen(onBack: () -> Unit, viewModel: AdminSupportPaymentIssuesViewModel = viewModel()) {
    val state by viewModel.state.collectAsState()
    val message by viewModel.message.collectAsState()
    val snackbar = remember { SnackbarHostState() }
    var resolving by remember { mutableStateOf<SupportPaymentIssue?>(null) }

    ReserveScaffold(
        title = "مشاكل دفعات الدعم", onBack = onBack, state = state, snackbar = snackbar, message = message,
        onMessageShown = viewModel::messageShown, onRefresh = viewModel::load
    ) { rows ->
        val (open, resolved) = SupportPaymentIssueRules.grouped(rows)
        if (rows.isEmpty()) item { EmptyLine(SupportPaymentIssueRules.EMPTY) }
        if (open.isNotEmpty()) {
            item(key = "open") {
                Text(SupportPaymentIssueRules.OPEN_HEADER, style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(top = 4.dp))
            }
            items(open, key = { "issue-${it.id}" }) { IssueCard(it) { resolving = it } }
        }
        if (resolved.isNotEmpty()) {
            item(key = "resolved") { SectionHeading(SupportPaymentIssueRules.RESOLVED_HEADER) }
            items(resolved, key = { "issue-${it.id}" }) { IssueCard(it) {} }
        }
    }

    resolving?.let { issue ->
        NotesDialog(
            title = SupportPaymentIssueRules.CONFIRM_TITLE,
            message = SupportPaymentIssueRules.CONFIRM_MESSAGE,
            subtitle = SupportPaymentIssueRules.confirmSubtitle(issue),
            onDismiss = { resolving = null }
        ) { _, notes -> viewModel.resolve(issue, notes) }
    }
}

@Composable
private fun IssueCard(i: SupportPaymentIssue, onResolve: () -> Unit) {
    val color = if (i.isOpen) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.Top) {
                Text(i.business, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold)
                Spacer(Modifier.width(8.dp))
                AdminBadge(SupportPaymentIssueRules.badge(i), color)
            }
            Text(SupportPaymentIssueRules.programmeLine(i), style = MaterialTheme.typography.bodyMedium)
            Text(SupportPaymentIssueRules.amount(i), style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold, color = color)
            Muted(SupportPaymentIssueRules.weekLine(i))
            SupportPaymentIssueRules.referenceLine(i)?.let { Muted(it) }
            Muted(SupportPaymentIssueRules.reportedLine(i))
            if (i.isOpen) {
                Button(onClick = onResolve, modifier = Modifier.fillMaxWidth().padding(top = 4.dp)) {
                    Text(SupportPaymentIssueRules.CONFIRM_TITLE)
                }
            } else {
                Muted(SupportPaymentIssueRules.closedLine(i))
                SupportPaymentIssueRules.notesLine(i)?.let { NoteBox(it, WathbTealLight) }
            }
        }
    }
}
