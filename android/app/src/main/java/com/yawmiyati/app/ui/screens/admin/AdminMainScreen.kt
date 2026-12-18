package com.yawmiyati.app.ui.screens.admin

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Business
import androidx.compose.material.icons.filled.Group
import androidx.compose.material.icons.filled.Handyman
import androidx.compose.material.icons.filled.Work
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.yawmiyati.app.data.api.AdminBusinessProfile
import com.yawmiyati.app.data.api.AdminWorkerProfile
import com.yawmiyati.app.data.api.JobListingResponse
import com.yawmiyati.app.data.admin.ReserveSection
import com.yawmiyati.app.ui.screens.admin.fund.FundRoute
import com.yawmiyati.app.ui.screens.admin.fund.FundRouteScreen
import com.yawmiyati.app.ui.screens.admin.programmes.ProgrammesRoute
import com.yawmiyati.app.ui.screens.admin.programmes.ProgrammesRouteScreen
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveHubScreen
import com.yawmiyati.app.ui.screens.admin.reserve.ReserveSectionScreen
import com.yawmiyati.app.ui.screens.admin.tools.AppErrorsScreen
import com.yawmiyati.app.ui.screens.admin.tools.CategoriesScreen
import com.yawmiyati.app.ui.screens.admin.tools.ReconciliationScreen
import com.yawmiyati.app.ui.screens.admin.tools.SmsPreviewScreen
import com.yawmiyati.app.ui.screens.admin.tools.SmsScreen
import com.yawmiyati.app.ui.screens.admin.tools.SupportPaymentIssuesScreen
import com.yawmiyati.app.viewmodels.AdminTool

/** The admin screens opened above the tabs (iOS pushes them on the tab's navigation stack). */
private sealed interface AdminRoute {
    data class Business(val business: AdminBusinessProfile) : AdminRoute
    data class AddJob(val business: AdminBusinessProfile) : AdminRoute
    data class Job(val job: JobListingResponse) : AdminRoute
    data class Publish(val job: JobListingResponse) : AdminRoute
    /** The applicants, acted on for the business. */
    data class Applicants(val job: JobListingResponse) : AdminRoute
    /** A row of «أدوات الإدارة». */
    data class Tool(val tool: AdminTool) : AdminRoute
    /** A screen of «الرصيد المحجوز». */
    data class Reserve(val section: ReserveSection) : AdminRoute
    /** A screen of «المؤسسات والبرامج». */
    data class Programmes(val route: ProgrammesRoute) : AdminRoute
    /** A screen of «صندوق وَثْب». */
    data class Fund(val route: FundRoute) : AdminRoute
    /** «معاينة بدون إرسال» of «الرسائل النصية». */
    data object SmsPreview : AdminRoute
    /** «محفظة الأجر» of a worker (from «العمال»). */
    data class WorkerWallet(val worker: AdminWorkerProfile) : AdminRoute
}

/** Admin home: «المنشآت»، «فرص العمل»، «العمال»، «أدوات الإدارة» (الاعتراضات، إرسال إشعار، البلاغات، حسابي…). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminMainScreen(
    onLogout: () -> Unit
) {
    var selectedTab by rememberSaveable { mutableIntStateOf(0) }
    val stack = remember { mutableStateListOf<AdminRoute>() }
    val snackbarHostState = remember { SnackbarHostState() }
    var flash by remember { mutableStateOf<String?>(null) }

    fun push(route: AdminRoute) { stack.add(route) }
    fun pop() { if (stack.isNotEmpty()) stack.removeAt(stack.lastIndex) }
    fun popWith(message: String) { pop(); flash = message }

    BackHandler(enabled = stack.isNotEmpty()) { pop() }

    LaunchedEffect(flash) {
        flash?.let { snackbarHostState.showSnackbar(it); flash = null }
    }

    Box(Modifier.fillMaxSize()) {
        when (val top = stack.lastOrNull()) {
            is AdminRoute.Business -> AdminBusinessDetailScreen(
                business = top.business,
                onBack = ::pop,
                onDone = ::popWith,
                onAddJob = { push(AdminRoute.AddJob(top.business)) },
                onOpenJob = { push(AdminRoute.Job(it)) },
                onPublish = { push(AdminRoute.Publish(it)) }
            )
            is AdminRoute.AddJob -> AdminAddJobScreen(
                business = top.business,
                onBack = ::pop,
                onSaved = ::popWith
            )
            is AdminRoute.Job -> AdminJobDetailScreen(
                job = top.job,
                onBack = ::pop,
                onPublish = { push(AdminRoute.Publish(it)) },
                onOpenApplicants = { push(AdminRoute.Applicants(it)) }
            )
            is AdminRoute.Applicants -> AdminApplicantsScreen(job = top.job, onBack = ::pop)
            is AdminRoute.Publish -> AdminPublishConfirmScreen(
                job = top.job,
                onBack = ::pop,
                onPublished = { message ->
                    pop()
                    // The job's details show the old status: go back past them to the list.
                    (stack.lastOrNull() as? AdminRoute.Job)?.takeIf { it.job.id == top.job.id }?.let { pop() }
                    flash = message
                }
            )
            is AdminRoute.Tool -> when (top.tool) {
                AdminTool.DISPUTES -> AdminDisputesScreen(onBack = ::pop)
                AdminTool.REPORTS -> AdminReportsScreen(onBack = ::pop)
                AdminTool.ANNOUNCEMENT -> AdminAnnouncementScreen(onBack = ::pop)
                AdminTool.ACCOUNT -> AdminAccountScreen(onBack = ::pop, onLogout = onLogout)
                AdminTool.RESERVE -> ReserveHubScreen(onBack = ::pop, onOpen = { push(AdminRoute.Reserve(it)) })
                AdminTool.INSTITUTIONS -> ProgrammesRouteScreen(
                    ProgrammesRoute.Hub, onBack = ::pop, onOpen = { push(AdminRoute.Programmes(it)) }, onDone = ::popWith
                )
                AdminTool.FUND -> FundRouteScreen(
                    FundRoute.Hub, onBack = ::pop, onOpen = { push(AdminRoute.Fund(it)) }, onDone = ::popWith
                )
                AdminTool.CATEGORIES -> CategoriesScreen(onBack = ::pop)
                AdminTool.APP_ERRORS -> AppErrorsScreen(onBack = ::pop)
                AdminTool.RECONCILIATION -> ReconciliationScreen(onBack = ::pop)
                AdminTool.SUPPORT_PAYMENT_ISSUES -> SupportPaymentIssuesScreen(onBack = ::pop)
                AdminTool.SMS -> SmsScreen(onBack = ::pop, onPreview = { push(AdminRoute.SmsPreview) })
            }
            is AdminRoute.Reserve -> ReserveSectionScreen(top.section, onBack = ::pop)
            is AdminRoute.Programmes -> ProgrammesRouteScreen(
                top.route, onBack = ::pop, onOpen = { push(AdminRoute.Programmes(it)) }, onDone = ::popWith
            )
            AdminRoute.SmsPreview -> SmsPreviewScreen(onBack = ::pop)
            is AdminRoute.WorkerWallet -> WorkerWalletScreen(top.worker, onBack = ::pop)
            is AdminRoute.Fund -> FundRouteScreen(
                top.route, onBack = ::pop, onOpen = { push(AdminRoute.Fund(it)) }, onDone = ::popWith
            )
            null -> Column(Modifier.fillMaxSize()) {
                // The NavigationBar below pads itself for the system navigation bar: the tab's own Scaffold
                // must not add that inset again (a blank band above the bar, and twice it with the keyboard open).
                Box(modifier = Modifier.weight(1f).consumeWindowInsets(WindowInsets.navigationBars)) {
                    when (selectedTab) {
                        0 -> AdminVerificationScreen(
                            onLogout = onLogout,
                            onOpenBusiness = { push(AdminRoute.Business(it)) }
                        )
                        1 -> AdminJobsScreen(onOpenJob = { push(AdminRoute.Job(it)) })
                        2 -> AdminWorkersScreen(onOpenWallet = { push(AdminRoute.WorkerWallet(it)) })
                        3 -> AdminToolsScreen(onOpen = { push(AdminRoute.Tool(it)) })
                    }
                }

                NavigationBar {
                    NavigationBarItem(
                        selected = selectedTab == 0,
                        onClick  = { selectedTab = 0 },
                        icon     = { Icon(Icons.Filled.Business, contentDescription = "المنشآت") },
                        label    = { Text("المنشآت") }
                    )
                    NavigationBarItem(
                        selected = selectedTab == 1,
                        onClick  = { selectedTab = 1 },
                        icon     = { Icon(Icons.Filled.Work, contentDescription = "فرص العمل") },
                        label    = { Text("فرص العمل") }
                    )
                    NavigationBarItem(
                        selected = selectedTab == 2,
                        onClick  = { selectedTab = 2 },
                        icon     = { Icon(Icons.Filled.Group, contentDescription = "العمال") },
                        label    = { Text("العمال") }
                    )
                    NavigationBarItem(
                        selected = selectedTab == 3,
                        onClick  = { selectedTab = 3 },
                        icon     = { Icon(Icons.Filled.Handyman, contentDescription = "أدوات الإدارة") },
                        label    = { Text("أدوات الإدارة") }
                    )
                }
            }
        }

        SnackbarHost(
            snackbarHostState,
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .padding(bottom = if (stack.isEmpty()) 88.dp else 16.dp)
        )
    }
}
