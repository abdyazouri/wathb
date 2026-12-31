package com.yawmiyati.app.ui.screens.business

import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.placements.isPlacementDay
import com.yawmiyati.app.viewmodels.AssignmentsUiState
import com.yawmiyati.app.viewmodels.AssignmentsViewModel
import com.yawmiyati.app.data.push.HomeTab
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountCircle
import androidx.compose.material.icons.filled.Group
import androidx.compose.material.icons.filled.Payments
import androidx.compose.material.icons.filled.Work
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.viewmodels.AuthViewModel
import com.yawmiyati.app.viewmodels.NotificationsViewModel

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BusinessMainScreen(
    onCreateJob: () -> Unit,
    onViewApplications: (jobId: String) -> Unit,
    onManageAssignment: (assignmentId: String, workerPhone: String, assignmentStatus: String) -> Unit = { _, _, _ -> },
    onOpenNotifications: () -> Unit = {},
    onOpenPayment: (wageId: String) -> Unit = {},
    onLogout: () -> Unit,
    onOpenBlocked: () -> Unit = {},
    onOpenSupportPayments: () -> Unit = {},
    onOpenReserve: () -> Unit = {},
    /** «فرص العمل الممتدة» (docs/PLACEMENTS.md, section 14): entry points shown only while the server's rules say so. */
    onOpenPlacement: (placementId: Int) -> Unit = {},
    onCreatePlacement: () -> Unit = {},
    onOpenHostSeat: (seatId: Int) -> Unit = {},
    onOpenPeriod: (periodPayId: Int) -> Unit = {},
    /** A tab to open (from a tapped notification); [onTabOpened] clears it. */
    openTab: HomeTab? = null,
    onTabOpened: () -> Unit = {},
    authViewModel: AuthViewModel = viewModel(),
    notificationsViewModel: NotificationsViewModel = viewModel(),
    assignmentsViewModel: AssignmentsViewModel = viewModel()
) {
    // The server's rules decide whether placements exist at all.
    LaunchedEffect(Unit) { AppRules.refresh() }
    // The generated days of placement seats: their wages are paid by period, never listed day by day.
    val assignmentsState by assignmentsViewModel.uiState.collectAsState()
    val placementAssignmentIds = (assignmentsState as? AssignmentsUiState.Success)?.assignments.orEmpty()
        .filter { it.isPlacementDay }.map { it.id }.toSet()
    var selectedTab by rememberSaveable { mutableIntStateOf(0) }
    LaunchedEffect(openTab) {
        val tab = openTab ?: return@LaunchedEffect
        selectedTab = when (tab) {
            HomeTab.JOBS -> 0
            HomeTab.MY_WORK -> 1
            HomeTab.ACCOUNT -> 3
        }
        onTabOpened()
    }
    val unreadCount by notificationsViewModel.unreadCount.collectAsState()

    Column(modifier = Modifier.fillMaxSize()) {
        // The NavigationBar below pads itself for the system navigation bar: the tab's own Scaffold
        // must not add that inset again (a blank band above the bar, and twice it with the keyboard open).
        Box(modifier = Modifier.weight(1f).consumeWindowInsets(WindowInsets.navigationBars)) {
            when (selectedTab) {
                0 -> BusinessHomeScreen(
                    onCreateJob        = onCreateJob,
                    onViewApplications = onViewApplications,
                    onWages            = { selectedTab = 2 },
                    onNotifications    = onOpenNotifications,
                    unreadCount        = unreadCount,
                    onOpenPlacement    = onOpenPlacement,
                    onCreatePlacement  = onCreatePlacement,
                )
                1 -> BusinessAssignmentsTab(onManageAssignment = onManageAssignment, onOpenPayment = onOpenPayment, viewModel = assignmentsViewModel)
                2 -> WageObligationsScreen(onPay = onOpenPayment, placementAssignmentIds = placementAssignmentIds, onOpenPeriod = onOpenPeriod)
                3 -> BusinessProfileScreen(
                    onBack    = {},
                    onLogout  = {
                        authViewModel.logout()
                        onLogout()
                    },
                    onOpenBlocked = onOpenBlocked,
                    onOpenSupportPayments = onOpenSupportPayments,
                    onOpenReserve = onOpenReserve
                )
            }
        }

        NavigationBar {
            NavigationBarItem(
                selected = selectedTab == 0,
                onClick  = { selectedTab = 0 },
                icon     = { Icon(Icons.Filled.Work, contentDescription = "فرص العمل") },
                label    = { Text("فرص العمل") }
            )
            NavigationBarItem(
                selected = selectedTab == 1,
                onClick  = { selectedTab = 1 },
                icon     = { Icon(Icons.Filled.Group, contentDescription = "المهام") },
                label    = { Text("المهام") }
            )
            NavigationBarItem(
                selected = selectedTab == 2,
                onClick  = { selectedTab = 2 },
                icon     = { Icon(Icons.Filled.Payments, contentDescription = "الأجور") },
                label    = { Text("الأجور") }
            )
            NavigationBarItem(
                selected = selectedTab == 3,
                onClick  = { selectedTab = 3 },
                icon     = { Icon(Icons.Filled.AccountCircle, contentDescription = "حسابي") },
                label    = { Text("حسابي") }
            )
        }
    }
}
