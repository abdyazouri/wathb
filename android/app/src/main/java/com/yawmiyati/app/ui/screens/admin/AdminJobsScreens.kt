package com.yawmiyati.app.ui.screens.admin

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.Card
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
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.data.api.AdminBusinessProfile
import com.yawmiyati.app.data.api.JobListingResponse
import com.yawmiyati.app.ui.components.EmptyState
import com.yawmiyati.app.ui.components.SupportBadge
import com.yawmiyati.app.viewmodels.AdminJobLabels
import com.yawmiyati.app.ui.components.ErrorMessage
import com.yawmiyati.app.ui.components.LoadingIndicator
import com.yawmiyati.app.ui.components.PullableState
import com.yawmiyati.app.ui.components.Refreshable
import com.yawmiyati.app.ui.screens.business.JobForm
import com.yawmiyati.app.ui.utils.StatusLabels
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.formatArabicTime
import com.yawmiyati.app.ui.utils.formatArabicWage
import com.yawmiyati.app.ui.utils.toArabic
import com.yawmiyati.app.viewmodels.AdminJobActionState
import com.yawmiyati.app.viewmodels.AdminJobActionsViewModel
import com.yawmiyati.app.viewmodels.AdminJobFilter
import com.yawmiyati.app.viewmodels.AdminJobsUiState
import com.yawmiyati.app.viewmodels.AdminJobsViewModel
import com.yawmiyati.app.viewmodels.isDraft

// ── «فرص العمل»: every business's jobs ──────────────────────────────────────────

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminJobsScreen(
    onOpenJob: (JobListingResponse) -> Unit,
    viewModel: AdminJobsViewModel = viewModel()
) {
    val uiState by viewModel.uiState.collectAsState()
    val filter by viewModel.filter.collectAsState()

    // Also reloads when coming back from a job's details or a publish.
    LaunchedEffect(Unit) { viewModel.load() }

    Scaffold(topBar = { TopAppBar(title = { Text("فرص العمل") }) }) { padding ->
        Column(Modifier.padding(padding)) {
            AdminJobFilterChips(selected = filter, onSelect = viewModel::setFilter)
            Refreshable(isRefreshing = false, onRefresh = viewModel::load) {
                when (val state = uiState) {
                    is AdminJobsUiState.Loading -> PullableState { LoadingIndicator() }
                    is AdminJobsUiState.Error -> PullableState {
                        ErrorMessage(message = state.message, onRetry = viewModel::load)
                    }
                    is AdminJobsUiState.Success -> if (state.jobs.isEmpty()) {
                        PullableState { EmptyState("لا توجد فرص عمل") }
                    } else {
                        LazyColumn(
                            verticalArrangement = Arrangement.spacedBy(10.dp),
                            modifier = Modifier.padding(horizontal = 16.dp)
                        ) {
                            item {
                                Text(
                                    "العدد: ${state.total.toArabic()}",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                            items(state.jobs, key = { it.id }) { job ->
                                AdminJobCard(job, showBusiness = true, onClick = { onOpenJob(job) })
                            }
                            if (state.nextPage != null) {
                                item {
                                    OutlinedButton(
                                        onClick = viewModel::loadMore,
                                        enabled = !state.loadingMore,
                                        modifier = Modifier.fillMaxWidth()
                                    ) { Text("عرض المزيد") }
                                }
                            }
                            item { Spacer(Modifier.height(16.dp)) }
                        }
                    }
                }
            }
        }
    }
}

@Composable
internal fun AdminJobFilterChips(
    selected: AdminJobFilter,
    onSelect: (AdminJobFilter) -> Unit,
    counts: Map<AdminJobFilter, Int>? = null,
    modifier: Modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
) {
    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = modifier) {
        items(AdminJobFilter.entries) { f ->
            val label = counts?.get(f)?.let { "${f.title} (${it.toArabic()})" } ?: f.title
            FilterChip(selected = selected == f, onClick = { onSelect(f) }, label = { Text(label) })
        }
    }
}

@Composable
internal fun AdminJobCard(job: JobListingResponse, showBusiness: Boolean, onClick: () -> Unit) {
    Card(modifier = Modifier.fillMaxWidth().clickable(onClick = onClick)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.Top
            ) {
                Text(job.title, style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                JobStatusBadge(job.status)
            }
            if (showBusiness) {
                Text(job.businessName, style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Text(
                "${formatArabicDate(job.workDate)} · ${formatArabicTime(job.startTime)} – ${formatArabicTime(job.endTime)}",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Text(
                "${formatArabicWage(job.wageAmount, job.wageCurrency, job.wageBasis)} · " +
                    "${job.numWorkersNeeded.toArabic()} عمال · ${job.locationCity}",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            SupportBadge(job.support, null)
        }
    }
}

@Composable
internal fun JobStatusBadge(status: String) {
    val color: Color = when (status) {
        "PUBLISHED"             -> MaterialTheme.colorScheme.primary
        "PENDING_REVIEW"        -> MaterialTheme.colorScheme.secondary
        "FILLED", "IN_PROGRESS" -> MaterialTheme.colorScheme.tertiary
        "CANCELLED"             -> MaterialTheme.colorScheme.error
        else                    -> MaterialTheme.colorScheme.onSurfaceVariant
    }
    Surface(color = color.copy(alpha = 0.12f), shape = MaterialTheme.shapes.small) {
        Text(
            StatusLabels.job(status),
            style = MaterialTheme.typography.labelSmall,
            color = color,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp)
        )
    }
}

// ── Job details (read-only; a draft can be published on behalf from here) ─────

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminJobDetailScreen(
    job: JobListingResponse,
    onBack: () -> Unit,
    onPublish: (JobListingResponse) -> Unit,
    onOpenApplicants: (JobListingResponse) -> Unit = {}
) {
    Scaffold(topBar = { AdminTopBar("تفاصيل فرصة العمل", onBack) }) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            JobStatusBadge(job.status)
            JobTerms(job)
            if (job.isDraft) {
                Button(onClick = { onPublish(job) }, modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) {
                    Text("نشر نيابة عن المنشأة")
                }
            } else {
                androidx.compose.material3.OutlinedButton(
                    onClick = { onOpenApplicants(job) }, modifier = Modifier.fillMaxWidth().padding(top = 8.dp)
                ) { Text("المتقدّمون (نيابة عن المنشأة)") }
            }
        }
    }
}

/** The full terms, confirmed before publishing. Only this exact version is published. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminPublishConfirmScreen(
    job: JobListingResponse,
    onBack: () -> Unit,
    onPublished: (String) -> Unit,
    viewModel: AdminJobActionsViewModel = viewModel()
) {
    val actionState by viewModel.actionState.collectAsState()
    var reason by rememberSaveable { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(actionState) {
        when (val s = actionState) {
            is AdminJobActionState.Done -> { viewModel.resetAction(); onPublished(s.message) }
            is AdminJobActionState.Error -> { error = s.message; viewModel.resetAction() }
            else -> {}
        }
    }

    Scaffold(topBar = { AdminTopBar("تأكيد النشر", onBack) }) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Text("راجع الشروط قبل النشر", style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            JobTerms(job)
            HorizontalDivider(Modifier.padding(vertical = 4.dp))
            OutlinedTextField(
                value = reason,
                onValueChange = { reason = it },
                label = { Text("سبب النشر نيابة عن المنشأة (اختياري)") },
                supportingText = { Text("لا تكتب اسمًا أو رقم هاتف في الملاحظة") },
                modifier = Modifier.fillMaxWidth(),
                maxLines = 3
            )
            Text("بعد النشر يرى العمال فرصة العمل فورًا ويصل إشعار للمنشأة.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium) }
            val loading = actionState is AdminJobActionState.Loading
            Button(
                onClick = { error = null; viewModel.publish(job, reason) },
                enabled = !loading,
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp)
            ) {
                if (loading) CircularProgressIndicator(
                    modifier = Modifier.height(20.dp), strokeWidth = 2.dp,
                    color = MaterialTheme.colorScheme.onPrimary
                ) else Text("تأكيد النشر")
            }
        }
    }
}

/** «إضافة فرصة عمل نيابة عن المنشأة»: the business's own form; the server validates it the same way and keeps it a draft. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminAddJobScreen(
    business: AdminBusinessProfile,
    onBack: () -> Unit,
    onSaved: (String) -> Unit,
    viewModel: AdminJobActionsViewModel = viewModel()
) {
    val actionState by viewModel.actionState.collectAsState()
    val snackbarHostState = remember { SnackbarHostState() }

    LaunchedEffect(actionState) {
        when (val s = actionState) {
            is AdminJobActionState.Done -> { viewModel.resetAction(); onSaved(s.message) }
            is AdminJobActionState.Error -> { snackbarHostState.showSnackbar(s.message); viewModel.resetAction() }
            else -> {}
        }
    }

    Scaffold(
        topBar = { AdminTopBar(business.legalName, onBack) },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { padding ->
        JobForm(
            submitLabel = "حفظ كمسودة",
            footnote = "تُحفظ فرصة العمل مسودة باسم المنشأة ويصل إشعار لصاحبها. لا تُنشر إلا بعد مراجعة الشروط وتأكيدها من قائمة المسودات.",
            isLoading = actionState is AdminJobActionState.Loading,
            onSubmit = { viewModel.createJob(business.id, it) },
            modifier = Modifier.padding(padding).consumeWindowInsets(padding),
            businessId = business.id
        )
    }
}

// ── Shared pieces ─────────────────────────────────────────────────────────────

/** The full terms of a job: date, hours, wage, workers, address and every condition. */
@Composable
internal fun JobTerms(job: JobListingResponse) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(job.title, style = MaterialTheme.typography.titleLarge)
        AdminDetailRow("المنشأة", job.businessName)
        HorizontalDivider()
        AdminDetailRow("تاريخ العمل", formatArabicDate(job.workDate))
        AdminDetailRow("الساعات", "${formatArabicTime(job.startTime)} – ${formatArabicTime(job.endTime)}")
        AdminDetailRow("الأجر", formatArabicWage(job.wageAmount, job.wageCurrency, job.wageBasis))
        AdminDetailRow("عدد العمال", job.numWorkersNeeded.toArabic())
        AdminDetailRow("المدينة", job.locationCity)
        AdminDetailRow("العنوان", job.locationAddress)
        AdminDetailRow("الدفع", AdminJobLabels.payment(job))
        SupportBadge(job.support, null)
        if (job.isFunded) AdminDetailRow("التمويل", "ممولة من صندوق دعم العمال")
        TermsSection("وصف فرصة العمل", job.description)
        TermsSection("المهارات المطلوبة", job.requiredSkills)
        TermsSection("اشتراطات الحضور", job.attendanceRequirements)
        TermsSection("سياسة الإلغاء", job.cancellationPolicy)
        TermsSection("شروط إضافية", job.additionalConditions)
    }
}

@Composable
private fun TermsSection(title: String, text: String?) {
    if (text.isNullOrBlank()) return
    HorizontalDivider()
    Text(title, style = MaterialTheme.typography.titleSmall)
    Text(text, style = MaterialTheme.typography.bodyMedium)
}

@Composable
internal fun AdminDetailRow(label: String, value: String) {
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Text(label, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.weight(1f))
        Text(value, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1.4f))
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun AdminTopBar(title: String, onBack: () -> Unit) {
    TopAppBar(
        title = { Text(title) },
        navigationIcon = {
            IconButton(onClick = onBack) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "رجوع")
            }
        }
    )
}
