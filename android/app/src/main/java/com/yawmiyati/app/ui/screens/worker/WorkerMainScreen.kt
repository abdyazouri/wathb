package com.yawmiyati.app.ui.screens.worker

import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.placements.PlacementsGate
import com.yawmiyati.app.data.push.HomeTab
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Assignment
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Map
import androidx.compose.material.icons.filled.Person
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
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.lifecycle.viewmodel.compose.viewModel
import com.yawmiyati.app.viewmodels.AuthViewModel
import com.yawmiyati.app.viewmodels.JobsViewModel
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun WorkerMainScreen(
    onJobClick: (jobId: String) -> Unit,
    onManageAssignment: (assignmentId: String, workerPhone: String, businessPhone: String, assignmentStatus: String) -> Unit,
    onLogout: () -> Unit,
    onOpenNotifications: () -> Unit = {},
    onOpenBlocked: () -> Unit = {},
    /** «فرص العمل الممتدة»: shown only while the server's rules say so and the worker has something (PlacementsGate). */
    onOpenPlacement: (placementId: Int) -> Unit = {},
    onOpenSeat: (seatId: Int) -> Unit = {},
    blockedBusiness: Boolean = false,
    onBlockedBusinessShown: () -> Unit = {},
    /** A tab to open (from a tapped notification); [onTabOpened] clears it. */
    openTab: HomeTab? = null,
    onTabOpened: () -> Unit = {},
    authViewModel: AuthViewModel = viewModel(),
    jobsViewModel: JobsViewModel = viewModel()
) {
    var selectedTab by rememberSaveable { mutableIntStateOf(0) }
    LaunchedEffect(openTab) {
        val tab = openTab ?: return@LaunchedEffect
        selectedTab = when (tab) {
            HomeTab.JOBS -> 0
            HomeTab.MY_WORK -> 1
            HomeTab.ACCOUNT -> 3
        }
        // New supported opportunities: show the list as it is now.
        if (tab == HomeTab.JOBS) jobsViewModel.refresh()
        onTabOpened()
    }
    val snackbarHostState = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    // The server's rules decide whether placements exist at all; then one look at the worker's lists.
    LaunchedEffect(Unit) { AppRules.refresh(); PlacementsGate.refreshWorker() }

    // Back from «حظر هذه المنشأة»: reload the list and the map so its opportunities disappear.
    LaunchedEffect(blockedBusiness) {
        if (blockedBusiness) {
            jobsViewModel.refresh()
            onBlockedBusinessShown()
            scope.launch { snackbarHostState.showSnackbar("تم حظر المنشأة") }
        }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        // The NavigationBar below pads itself for the system navigation bar: the tab's own Scaffold
        // must not add that inset again (a blank band above the bar, and twice it with the keyboard open).
        Box(modifier = Modifier.weight(1f).consumeWindowInsets(WindowInsets.navigationBars)) {
            when (selectedTab) {
                0 -> WorkerHomeScreen(
                    onJobClick       = onJobClick,
                    onMyApplications = { selectedTab = 1 },
                    onMyAssignments  = { selectedTab = 1 },
                    onMyWages        = { selectedTab = 1 },
                    onProfile        = { selectedTab = 3 },
                    onLogout         = {},
                    onNotifications  = onOpenNotifications,
                    onOpenPlacement  = onOpenPlacement,
                )
                1 -> WorkerMyWorkScreen(onManageAssignment = onManageAssignment, onOpenPlacement = onOpenPlacement, onOpenSeat = onOpenSeat)
                2 -> WorkerMapScreen(onJobClick = onJobClick)
                3 -> WorkerProfileScreen(
                    onLogout = {
                        authViewModel.logout()
                        onLogout()
                    },
                    onOpenBlocked = onOpenBlocked
                )
            }
            SnackbarHost(snackbarHostState, modifier = Modifier.align(Alignment.BottomCenter))
        }

        NavigationBar {
            NavigationBarItem(
                selected = selectedTab == 0,
                onClick  = { selectedTab = 0 },
                icon     = { Icon(Icons.Filled.Home, contentDescription = "الرئيسية") },
                label    = { Text("الرئيسية") }
            )
            NavigationBarItem(
                selected = selectedTab == 1,
                onClick  = { selectedTab = 1 },
                icon     = { Icon(Icons.AutoMirrored.Filled.Assignment, contentDescription = "شغلي") },
                label    = { Text("شغلي") }
            )
            NavigationBarItem(
                selected = selectedTab == 2,
                onClick  = { selectedTab = 2 },
                icon     = { Icon(Icons.Filled.Map, contentDescription = "الخريطة") },
                label    = { Text("الخريطة") }
            )
            NavigationBarItem(
                selected = selectedTab == 3,
                onClick  = { selectedTab = 3 },
                icon     = { Icon(Icons.Filled.Person, contentDescription = "حسابي") },
                label    = { Text("حسابي") }
            )
        }
    }
}
