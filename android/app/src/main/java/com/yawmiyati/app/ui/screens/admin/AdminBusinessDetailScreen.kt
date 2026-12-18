package com.yawmiyati.app.ui.screens.admin

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material.icons.filled.Phone
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.api.AdminBusinessProfile
import com.yawmiyati.app.data.api.JobListingResponse
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.utils.StatusLabels
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toLocalPhone
import com.yawmiyati.app.viewmodels.AdminBusinessActions
import com.yawmiyati.app.viewmodels.AdminJobActionsViewModel
import com.yawmiyati.app.viewmodels.AdminJobFilter
import com.yawmiyati.app.viewmodels.AdminViewModel
import com.yawmiyati.app.viewmodels.VerifyActionState
import com.yawmiyati.app.viewmodels.isDraft

/** «المنشآت» → one business: its details, its jobs (worked on behalf of the business), and its status. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminBusinessDetailScreen(
    business: AdminBusinessProfile,
    onBack: () -> Unit,
    onDone: (String) -> Unit,
    onAddJob: () -> Unit,
    onOpenJob: (JobListingResponse) -> Unit,
    onPublish: (JobListingResponse) -> Unit,
    viewModel: AdminViewModel = viewModel()
) {
    val actionState by viewModel.actionState.collectAsState()
    var error by remember { mutableStateOf<String?>(null) }
    val context = LocalContext.current

    LaunchedEffect(actionState) {
        when (val s = actionState) {
            is VerifyActionState.Done -> { viewModel.resetActionState(); onDone(s.message) }
            is VerifyActionState.Error -> { error = s.message; viewModel.resetActionState() }
            else -> {}
        }
    }

    Scaffold(topBar = { AdminTopBar(business.legalName, onBack) }) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Text("الحالة: ${StatusLabels.verificationForAdmin(business.verificationStatus)}",
                style = MaterialTheme.typography.bodyLarge)
            business.tradeName?.takeIf { it.isNotBlank() }?.let { AdminDetailRow("الاسم التجاري", it) }
            business.registrationNumber?.takeIf { it.isNotBlank() }?.let { AdminDetailRow("رقم التسجيل", it) }
            business.email?.takeIf { it.isNotBlank() }?.let { AdminDetailRow("البريد الإلكتروني", it) }
            business.locationCity?.takeIf { it.isNotBlank() }?.let { AdminDetailRow("المدينة", it) }
            business.locationAddress?.takeIf { it.isNotBlank() }?.let { AdminDetailRow("العنوان", it) }
            if (business.contactName.isNotBlank()) AdminDetailRow("جهة الاتصال", business.contactName)
            Row(verticalAlignment = Alignment.CenterVertically) {
                Row(Modifier.weight(1f)) { AdminDetailRow("هاتف الاتصال", business.contactPhone.toLocalPhone()) }
                if (business.contactPhone.isNotBlank()) {
                    IconButton(onClick = {
                        context.startActivity(
                            Intent(Intent.ACTION_DIAL, Uri.parse("tel:${business.contactPhone.toLocalPhone()}"))
                        )
                    }) { Icon(Icons.Filled.Phone, contentDescription = "اتصال") }
                }
            }
            business.verifiedAt?.takeIf { it.isNotBlank() }?.let { AdminDetailRow("تاريخ التوثيق", formatArabicDate(it.take(10))) }
            business.suspensionReason?.takeIf { it.isNotBlank() }?.let { AdminDetailRow("سبب الإيقاف", it) }
            val adminRepository = remember { com.yawmiyati.app.data.admin.AdminRepository() }
            AdminPasswordResetButton(accountLabel = business.legalName) { adminRepository.resetBusinessPassword(business.id) }
            HorizontalDivider(Modifier.padding(vertical = 4.dp))
            BusinessProgrammeProfileSection(business)

            val statusChange = @Composable {
                StatusChange(
                    status = business.verificationStatus,
                    isLoading = actionState is VerifyActionState.Loading,
                    error = error,
                    onConfirm = { action, reason ->
                        error = null
                        viewModel.verifyBusiness(business.id, action, if (AdminBusinessActions.needsReason(action)) reason.trim() else "")
                    }
                )
            }

            if (business.verificationStatus == "APPROVED") {
                // Already approved: its jobs come first; suspending stays folded away.
                BusinessJobsSection(business, onAddJob, onOpenJob, onPublish)
                HorizontalDivider(Modifier.padding(vertical = 6.dp))
                var expanded by rememberSaveable { mutableStateOf(false) }
                TextButton(onClick = { expanded = !expanded }, modifier = Modifier.fillMaxWidth()) {
                    Text("تغيير الحالة", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                    Icon(if (expanded) Icons.Filled.ExpandLess else Icons.Filled.ExpandMore, contentDescription = null)
                }
                if (expanded) statusChange()
            } else {
                Text("اختر الإجراء:", style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(top = 8.dp))
                statusChange()
                BusinessJobsSection(business, onAddJob, onOpenJob, onPublish)
            }
        }
    }
}

/** Only the actions that change the status (AdminBusinessActions). */
@Composable
private fun StatusChange(
    status: String,
    isLoading: Boolean,
    error: String?,
    onConfirm: (action: String, reason: String) -> Unit
) {
    val actions = remember(status) { AdminBusinessActions.forStatus(status) }
    var action by rememberSaveable(status) { mutableStateOf(actions.first().first) }
    var reason by rememberSaveable { mutableStateOf("") }
    val needsReason = AdminBusinessActions.needsReason(action)

    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        if (actions.size > 1) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                actions.forEach { (value, label) ->
                    FilterChip(selected = action == value, onClick = { action = value }, label = { Text(label) })
                }
            }
        }
        if (needsReason) {
            OutlinedTextField(
                value = reason,
                onValueChange = { reason = it },
                label = { Text("السبب (مطلوب)") },
                supportingText = { Text("لا تكتب اسمًا أو رقم هاتف في الملاحظة") },
                modifier = Modifier.fillMaxWidth(),
                maxLines = 3
            )
        }
        error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium) }
        Button(
            onClick = { onConfirm(action, reason) },
            enabled = !isLoading && (!needsReason || reason.isNotBlank()),
            colors = ButtonDefaults.buttonColors(
                containerColor = if (action == "approve") MaterialTheme.colorScheme.primary
                                 else MaterialTheme.colorScheme.error
            ),
            modifier = Modifier.fillMaxWidth().padding(top = 8.dp)
        ) {
            if (isLoading) CircularProgressIndicator(
                modifier = Modifier.height(20.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary
            ) else Text(if (actions.size > 1) "تأكيد" else actions.first().second)
        }
    }
}

/** Every job of the business by status; add a job as a draft and publish its drafts after confirming the terms. */
@Composable
private fun BusinessJobsSection(
    business: AdminBusinessProfile,
    onAddJob: () -> Unit,
    onOpenJob: (JobListingResponse) -> Unit,
    onPublish: (JobListingResponse) -> Unit,
    viewModel: AdminJobActionsViewModel = viewModel()
) {
    val jobs by viewModel.businessJobs.collectAsState()
    val jobsError by viewModel.jobsError.collectAsState()
    var filter by rememberSaveable { mutableStateOf(AdminJobFilter.ALL) }
    val approved = business.verificationStatus == "APPROVED"

    // Also reloads when coming back from the form or a publish.
    LaunchedEffect(business.id) { viewModel.loadBusinessJobs(business.id) }

    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        HorizontalDivider(Modifier.padding(vertical = 6.dp))
        Text("فرص عمل المنشأة", style = MaterialTheme.typography.titleMedium)

        if (approved) {
            OutlinedButton(onClick = onAddJob, modifier = Modifier.fillMaxWidth()) {
                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.padding(end = 6.dp))
                Text("إضافة فرصة عمل نيابة عن المنشأة")
            }
        } else {
            Text("تُضاف فرص العمل وتُنشر للمنشآت الموافق عليها فقط.", style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }

        val list = jobs
        when {
            list != null -> {
                AdminJobFilterChips(
                    selected = filter,
                    onSelect = { filter = it },
                    counts = AdminJobFilter.entries.associateWith { f -> list.count(f::matches) },
                    modifier = Modifier
                )
                val shown = list.filter(filter::matches)
                if (shown.isEmpty()) {
                    Text("لا توجد فرص عمل", style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                shown.forEach { job ->
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        AdminJobCard(job, showBusiness = false, onClick = { onOpenJob(job) })
                        if (job.isDraft && approved) {
                            Button(onClick = { onPublish(job) }, modifier = Modifier.fillMaxWidth()) {
                                Text("نشر نيابة عن المنشأة")
                            }
                        }
                    }
                }
            }
            jobsError != null -> ErrorMessage(
                message = jobsError!!,
                onRetry = { viewModel.loadBusinessJobs(business.id) },
                modifier = Modifier.height(160.dp)
            )
            else -> CircularProgressIndicator(Modifier.padding(16.dp))
        }
    }
}
