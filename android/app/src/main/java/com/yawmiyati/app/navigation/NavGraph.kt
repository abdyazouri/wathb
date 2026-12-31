package com.yawmiyati.app.navigation

import com.yawmiyati.app.ui.screens.placements.HostPlacementScreen
import com.yawmiyati.app.ui.screens.placements.HostSeatScreen
import com.yawmiyati.app.ui.screens.placements.PeriodPayScreen
import com.yawmiyati.app.ui.screens.placements.PlacementCreateScreen
import com.yawmiyati.app.ui.screens.placements.PlacementDetailScreen
import com.yawmiyati.app.ui.screens.placements.SeatScreen
import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.yawmiyati.app.YawmiyatiApp
import com.yawmiyati.app.data.auth.AuthRepository
import com.yawmiyati.app.data.auth.ConsentGate
import com.yawmiyati.app.data.auth.PasswordChange
import com.yawmiyati.app.data.auth.SessionEventBus
import com.yawmiyati.app.data.push.HomeTab
import com.yawmiyati.app.data.push.NotificationDestination
import com.yawmiyati.app.data.push.PushRouting
import com.yawmiyati.app.data.push.PushTarget
import com.yawmiyati.app.ui.screens.BlockedListScreen
import com.yawmiyati.app.ui.screens.NotificationsScreen
import com.yawmiyati.app.ui.screens.admin.AdminMainScreen
import com.yawmiyati.app.ui.screens.auth.ChangePasswordScreen
import com.yawmiyati.app.ui.screens.auth.CONSENT_VERSION
import com.yawmiyati.app.ui.screens.auth.ConsentScreen
import com.yawmiyati.app.ui.screens.auth.ForgotPasswordScreen
import com.yawmiyati.app.ui.screens.auth.LoginScreen
import com.yawmiyati.app.ui.screens.auth.RegisterScreen
import com.yawmiyati.app.ui.screens.business.BusinessAssignmentDetailScreen
import com.yawmiyati.app.ui.screens.business.BusinessMainScreen
import com.yawmiyati.app.ui.screens.business.BusinessProfileScreen
import com.yawmiyati.app.ui.screens.business.JobApplicationsScreen
import com.yawmiyati.app.ui.screens.business.JobCreateScreen
import com.yawmiyati.app.ui.screens.business.SupportPaymentsScreen
import com.yawmiyati.app.ui.screens.worker.JobDetailScreen
import com.yawmiyati.app.ui.screens.worker.WorkerAssignmentDetailScreen
import com.yawmiyati.app.ui.screens.worker.WorkerMainScreen
import com.yawmiyati.app.ui.screens.auth.UnlockScreen
import com.yawmiyati.app.ui.screens.business.WagePaymentScreen

/** A saved session opens behind the fingerprint/face lock when the user turned it on. */
fun startRouteFor(isLoggedIn: Boolean, biometricLogin: Boolean, homeRoute: String): String = when {
    !isLoggedIn -> Screen.Login.route
    biometricLogin -> Screen.Unlock.route
    else -> homeRoute
}

/** Set on the worker home entry after «حظر هذه المنشأة» so the list reloads. */
private const val BLOCKED_BUSINESS_KEY = "blocked_business"

/** Set on the home entry by a tapped notification: the tab to open (a [HomeTab] name). */
private const val HOME_TAB_KEY = "home_tab"

/** Routes where nobody is signed in yet (or the saved session is still locked). */
private val signedOutRoutes = setOf(
    Screen.Login.route, Screen.Unlock.route, Screen.Consent.route, Screen.ForgotPassword.route
)

/** Set on the login entry by «نسيت كلمة السر؟» once the password changed; shown there once. */
private const val PASSWORD_RESET_MESSAGE_KEY = "password_reset_message"

@Composable
fun YawmiyatiNavGraph(pendingPush: PushTarget? = null, onPushHandled: () -> Unit = {}) {
    val navController = rememberNavController()
    val tokenManager = YawmiyatiApp.instance.tokenManager
    val currentRoute = navController.currentBackStackEntryAsState().value?.destination?.route
    val signedIn = currentRoute != null && currentRoute !in signedOutRoutes &&
        !currentRoute.startsWith(Screen.Register.route)

    // A temporary password from an admin: «اختر كلمة مرور جديدة» replaces everything until it is done.
    val passwordChangeRequired = PasswordChange.required.collectAsState().value
    LaunchedEffect(passwordChangeRequired, signedIn, currentRoute) {
        if (passwordChangeRequired && signedIn && currentRoute != Screen.ChangePassword.route) {
            navController.navigate(Screen.ChangePassword.route) { popUpTo(0) { inclusive = true } }
        }
    }
    // An account that has not accepted the current consent: the consent replaces everything until it does.
    val consentRequired = ConsentGate.required.collectAsState().value
    LaunchedEffect(consentRequired, passwordChangeRequired, signedIn, currentRoute) {
        if (consentRequired && !passwordChangeRequired && signedIn && currentRoute != Screen.ConsentUpdate.route) {
            navController.navigate(Screen.ConsentUpdate.route) { popUpTo(0) { inclusive = true } }
        }
    }
    // A saved session (or one opened by fingerprint) checks once whether the account was reset.
    var checkedSavedSession by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(signedIn) {
        if (signedIn && !checkedSavedSession) {
            checkedSavedSession = true
            AuthRepository(tokenManager).checkPasswordChangeRequired()
        }
    }

    /** Opens where a tapped notification (push or in-app list) leads; see [PushRouting.destinationFor]. */
    fun openNotification(target: PushTarget) {
        val role = tokenManager.getRole()
        when (val destination = PushRouting.destinationFor(role, target)) {
            is NotificationDestination.Route -> {
                val current = navController.currentBackStackEntry?.destination?.route
                if (destination.route != current) navController.navigate(destination.route) { launchSingleTop = true }
            }
            is NotificationDestination.Home -> {
                val home = when (role) {
                    "WORKER" -> Screen.WorkerHome.route
                    "BUSINESS" -> Screen.BusinessHome.route
                    else -> return
                }
                // Back to the home screen already on the stack (or a fresh one); then its tab opens.
                val onStack = runCatching { navController.getBackStackEntry(home) }.isSuccess
                when {
                    !onStack -> navController.navigate(home) { popUpTo(0) { inclusive = true } }
                    navController.currentBackStackEntry?.destination?.route != home ->
                        navController.popBackStack(home, inclusive = false)
                }
                navController.currentBackStackEntry?.savedStateHandle?.set(HOME_TAB_KEY, destination.tab.name)
            }
            null -> {}
        }
    }

    // A tapped push opens its screen once someone is signed in (after the lock screen if it is on).
    LaunchedEffect(pendingPush, signedIn, passwordChangeRequired, consentRequired) {
        val target = pendingPush ?: return@LaunchedEffect
        if (!signedIn || passwordChangeRequired || consentRequired) return@LaunchedEffect
        openNotification(target)
        onPushHandled()
    }

    if (signedIn && !passwordChangeRequired && !consentRequired) NotificationPermissionOnce()

    val homeRoute = when (tokenManager.getRole()) {
        "WORKER"   -> Screen.WorkerHome.route
        "BUSINESS" -> Screen.BusinessHome.route
        "ADMIN"    -> Screen.AdminVerification.route
        else       -> Screen.Login.route
    }
    val startDestination = startRouteFor(tokenManager.isLoggedIn(), tokenManager.isBiometricLoginEnabled(), homeRoute)

    LaunchedEffect(Unit) {
        SessionEventBus.sessionExpired.collect {
            PasswordChange.clear()
            ConsentGate.clear()
            navController.navigate(Screen.Login.route) {
                popUpTo(0) { inclusive = true }
            }
        }
    }

    NavHost(navController = navController, startDestination = startDestination) {

        composable(Screen.Login.route) { entry ->
            val resetMessage by entry.savedStateHandle
                .getStateFlow<String?>(PASSWORD_RESET_MESSAGE_KEY, null).collectAsState()
            LoginScreen(
                message = resetMessage,
                onMessageShown = { entry.savedStateHandle[PASSWORD_RESET_MESSAGE_KEY] = null },
                onForgotPassword = { navController.navigate(Screen.ForgotPassword.route) { launchSingleTop = true } },
                onLoginSuccess = { role ->
                    val dest = when {
                        PasswordChange.required.value -> Screen.ChangePassword.route
                        ConsentGate.required.value -> Screen.ConsentUpdate.route
                        role == "WORKER"   -> Screen.WorkerHome.route
                        role == "BUSINESS" -> Screen.BusinessHome.route
                        role == "ADMIN"    -> Screen.AdminVerification.route
                        else               -> Screen.Login.route
                    }
                    navController.navigate(dest) {
                        popUpTo(Screen.Login.route) { inclusive = true }
                    }
                },
                onNavigateToRegister = { navController.navigate(Screen.Consent.route) }
            )
        }

        composable(Screen.ForgotPassword.route) {
            ForgotPasswordScreen(
                onDone = { message ->
                    navController.previousBackStackEntry?.savedStateHandle?.set(PASSWORD_RESET_MESSAGE_KEY, message)
                    if (!navController.popBackStack(Screen.Login.route, inclusive = false)) {
                        navController.navigate(Screen.Login.route) { popUpTo(0) { inclusive = true } }
                    }
                },
                onBack = { navController.popBackStack() }
            )
        }

        composable(Screen.Unlock.route) {
            val authVm: com.yawmiyati.app.viewmodels.AuthViewModel = androidx.lifecycle.viewmodel.compose.viewModel()
            UnlockScreen(
                onUnlocked = {
                    navController.navigate(homeRoute) { popUpTo(Screen.Unlock.route) { inclusive = true } }
                },
                onUsePassword = {
                    // Leave the saved session entirely; the password login starts a new one.
                    authVm.logout()
                    navController.navigate(Screen.Login.route) { popUpTo(Screen.Unlock.route) { inclusive = true } }
                }
            )
        }

        composable(Screen.ChangePassword.route) {
            ChangePasswordScreen(
                onChanged = {
                    val home = when (tokenManager.getRole()) {
                        "WORKER"   -> Screen.WorkerHome.route
                        "BUSINESS" -> Screen.BusinessHome.route
                        "ADMIN"    -> Screen.AdminVerification.route
                        else       -> Screen.Login.route
                    }
                    navController.navigate(home) { popUpTo(0) { inclusive = true } }
                },
                onLoggedOut = {
                    navController.navigate(Screen.Login.route) { popUpTo(0) { inclusive = true } }
                }
            )
        }

        composable(Screen.ConsentUpdate.route) {
            val vm: com.yawmiyati.app.viewmodels.ConsentUpdateViewModel = androidx.lifecycle.viewmodel.compose.viewModel()
            val state = vm.state.collectAsState().value
            LaunchedEffect(state) {
                if (state is com.yawmiyati.app.viewmodels.ConsentUpdateState.Done) {
                    navController.navigate(homeRoute) { popUpTo(0) { inclusive = true } }
                }
            }
            ConsentScreen(
                forExistingAccount = true,
                busy = state is com.yawmiyati.app.viewmodels.ConsentUpdateState.Loading ||
                    state is com.yawmiyati.app.viewmodels.ConsentUpdateState.Done,
                error = (state as? com.yawmiyati.app.viewmodels.ConsentUpdateState.Error)?.message,
                onAccepted = { version -> vm.accept(version) },
                onBack = {
                    vm.logout {
                        navController.navigate(Screen.Login.route) { popUpTo(0) { inclusive = true } }
                    }
                }
            )
        }

        composable(Screen.Consent.route) {
            ConsentScreen(
                onAccepted = { consentVersion ->
                    navController.navigate("${Screen.Register.route}?cv=$consentVersion")
                },
                onBack = { navController.popBackStack() }
            )
        }

        composable(
            route = "${Screen.Register.route}?cv={cv}",
            arguments = listOf(navArgument("cv") { type = NavType.IntType; defaultValue = CONSENT_VERSION })
        ) { backStackEntry ->
            val consentVersion = backStackEntry.arguments?.getInt("cv") ?: CONSENT_VERSION
            RegisterScreen(
                consentVersion = consentVersion,
                onRegisterSuccess = { role ->
                    val dest = when (role) {
                        "WORKER"   -> Screen.WorkerHome.route
                        "BUSINESS" -> Screen.BusinessHome.route
                        "ADMIN"    -> Screen.AdminVerification.route
                        else       -> Screen.Login.route
                    }
                    navController.navigate(dest) {
                        popUpTo(Screen.Consent.route) { inclusive = true }
                    }
                },
                onNavigateToLogin = {
                    navController.popBackStack(Screen.Login.route, inclusive = false)
                }
            )
        }

        // ── Worker ──────────────────────────────────────────────────────────────

        composable(Screen.WorkerHome.route) { entry ->
            val blockedBusiness by entry.savedStateHandle.getStateFlow(BLOCKED_BUSINESS_KEY, false).collectAsState()
            val openTab by entry.savedStateHandle.getStateFlow<String?>(HOME_TAB_KEY, null).collectAsState()
            WorkerMainScreen(
                openTab = openTab?.let { name -> HomeTab.entries.firstOrNull { it.name == name } },
                onTabOpened = { entry.savedStateHandle[HOME_TAB_KEY] = null },
                onJobClick = { jobId ->
                    navController.navigate(Screen.JobDetail.createRoute(jobId))
                },
                onManageAssignment = { assignmentId, workerPhone, businessPhone, assignmentStatus ->
                    navController.navigate(
                        Screen.WorkerAssignmentDetail.createRoute(assignmentId, workerPhone, businessPhone, assignmentStatus)
                    )
                },
                onLogout = {
                    navController.navigate(Screen.Login.route) {
                        popUpTo(0) { inclusive = true }
                    }
                },
                onOpenNotifications = {
                    navController.navigate(Screen.WorkerNotifications.route)
                },
                onOpenBlocked = { navController.navigate(Screen.Blocked.route) },
                onOpenPlacement = { id -> navController.navigate(Screen.PlacementDetail.createRoute(id)) },
                onOpenSeat = { id -> navController.navigate(Screen.Seat.createRoute(id)) },
                blockedBusiness = blockedBusiness,
                onBlockedBusinessShown = { entry.savedStateHandle[BLOCKED_BUSINESS_KEY] = false }
            )
        }

        composable(
            route = Screen.WorkerAssignmentDetail.route,
            arguments = listOf(
                navArgument("assignmentId") { type = NavType.StringType },
                navArgument("workerPhone") { type = NavType.StringType },
                navArgument("businessPhone") { type = NavType.StringType },
                navArgument("assignmentStatus") { type = NavType.StringType }
            )
        ) { backStackEntry ->
            val assignmentId     = backStackEntry.arguments?.getString("assignmentId") ?: return@composable
            val workerPhone      = backStackEntry.arguments?.getString("workerPhone") ?: ""
            val businessPhone    = backStackEntry.arguments?.getString("businessPhone") ?: ""
            val assignmentStatus = backStackEntry.arguments?.getString("assignmentStatus") ?: ""
            WorkerAssignmentDetailScreen(
                assignmentId     = assignmentId,
                workerPhone      = workerPhone,
                businessPhone    = businessPhone,
                assignmentStatus = assignmentStatus,
                onBack           = { navController.popBackStack() },
                onOpenSeat       = { id -> navController.navigate(Screen.Seat.createRoute(id)) }
            )
        }

        composable(
            route = Screen.JobDetail.route,
            arguments = listOf(navArgument("jobId") { type = NavType.StringType })
        ) { backStackEntry ->
            val jobId = backStackEntry.arguments?.getString("jobId") ?: return@composable
            JobDetailScreen(
                jobId = jobId,
                onBack = { navController.popBackStack() },
                onBlocked = {
                    // Back to the list (also when the details were opened from a notification).
                    val home = runCatching { navController.getBackStackEntry(Screen.WorkerHome.route) }.getOrNull()
                    home?.savedStateHandle?.set(BLOCKED_BUSINESS_KEY, true)
                    if (home == null || !navController.popBackStack(Screen.WorkerHome.route, inclusive = false)) {
                        navController.popBackStack()
                    }
                },
                onSessionExpired = {
                    navController.navigate(Screen.Login.route) {
                        popUpTo(0) { inclusive = true }
                    }
                }
            )
        }

        composable(Screen.WorkerNotifications.route) {
            NotificationsScreen(
                onBack = { navController.popBackStack() },
                onNavigate = { target -> openNotification(target) }
            )
        }

        // From a notification about an assignment (absence, wage reminder): its id is all there is.
        composable(
            route = Screen.WorkerAssignmentById.route,
            arguments = listOf(navArgument("assignmentId") { type = NavType.StringType })
        ) { backStackEntry ->
            val assignmentId = backStackEntry.arguments?.getString("assignmentId") ?: return@composable
            WorkerAssignmentDetailScreen(
                assignmentId = assignmentId,
                onBack       = { navController.popBackStack() },
                onOpenSeat   = { id -> navController.navigate(Screen.Seat.createRoute(id)) }
            )
        }

        // ── «فرص العمل الممتدة», the worker (docs/PLACEMENTS.md, section 14): reached only through gated entry points ──

        composable(Screen.PlacementDetail.route, arguments = listOf(navArgument("placementId") { type = NavType.IntType })) { backStackEntry ->
            val placementId = backStackEntry.arguments?.getInt("placementId") ?: return@composable
            PlacementDetailScreen(
                placementId = placementId,
                onBack = { navController.popBackStack() },
                onOpenSeat = { id -> navController.navigate(Screen.Seat.createRoute(id)) }
            )
        }

        composable(Screen.Seat.route, arguments = listOf(navArgument("seatId") { type = NavType.IntType })) { backStackEntry ->
            val seatId = backStackEntry.arguments?.getInt("seatId") ?: return@composable
            SeatScreen(
                seatId = seatId,
                onBack = { navController.popBackStack() },
                onOpenDay = { assignmentId -> navController.navigate(Screen.WorkerAssignmentById.createRoute(assignmentId)) }
            )
        }

        // ── Business ────────────────────────────────────────────────────────────

        composable(Screen.BusinessHome.route) { entry ->
            val openTab by entry.savedStateHandle.getStateFlow<String?>(HOME_TAB_KEY, null).collectAsState()
            BusinessMainScreen(
                openTab = openTab?.let { name -> HomeTab.entries.firstOrNull { it.name == name } },
                onTabOpened = { entry.savedStateHandle[HOME_TAB_KEY] = null },
                onCreateJob = { navController.navigate(Screen.JobCreate.route) },
                onViewApplications = { jobId ->
                    navController.navigate(Screen.JobApplications.createRoute(jobId))
                },
                onManageAssignment = { assignmentId, workerPhone, assignmentStatus ->
                    navController.navigate(Screen.BusinessAssignment.createRoute(assignmentId, workerPhone, assignmentStatus))
                },
                onOpenNotifications = {
                    navController.navigate(Screen.BusinessNotifications.route)
                },
                onOpenPayment = { wageId -> navController.navigate(Screen.WagePayment.createRoute(wageId)) },
                onOpenBlocked = { navController.navigate(Screen.Blocked.route) },
                onOpenSupportPayments = { navController.navigate(Screen.SupportPayments.route) },
                onOpenReserve = { navController.navigate(Screen.ReserveBalance.route) },
                onOpenPlacement = { id -> navController.navigate(Screen.HostPlacement.createRoute(id)) },
                onCreatePlacement = { navController.navigate(Screen.PlacementCreate.route) },
                onOpenHostSeat = { id -> navController.navigate(Screen.HostSeat.createRoute(id)) },
                onOpenPeriod = { id -> navController.navigate(Screen.PeriodPay.createRoute(id)) },
                onLogout = {
                    navController.navigate(Screen.Login.route) {
                        popUpTo(0) { inclusive = true }
                    }
                }
            )
        }

        composable(Screen.BusinessNotifications.route) {
            com.yawmiyati.app.ui.screens.NotificationsScreen(
                onBack = { navController.popBackStack() },
                onNavigate = { target -> openNotification(target) }
            )
        }

        // From a notification about an assignment (unpaid wage reminder): its id is all there is.
        composable(
            route = Screen.BusinessAssignmentById.route,
            arguments = listOf(navArgument("assignmentId") { type = NavType.StringType })
        ) { backStackEntry ->
            val assignmentId = backStackEntry.arguments?.getString("assignmentId") ?: return@composable
            BusinessAssignmentDetailScreen(
                assignmentId  = assignmentId,
                workerPhone   = "",
                onBack        = { navController.popBackStack() },
                onOpenPayment = { wageId -> navController.navigate(Screen.WagePayment.createRoute(wageId)) }
            )
        }

        composable(Screen.BusinessProfile.route) {
            val authVm: com.yawmiyati.app.viewmodels.AuthViewModel = androidx.lifecycle.viewmodel.compose.viewModel()
            val navigateToLogin = {
                navController.navigate(Screen.Login.route) { popUpTo(0) { inclusive = true } }
            }
            BusinessProfileScreen(
                onBack    = { navController.popBackStack() },
                onLogout  = { authVm.logout(); navigateToLogin() },
                onOpenBlocked = { navController.navigate(Screen.Blocked.route) },
                onOpenSupportPayments = { navController.navigate(Screen.SupportPayments.route) },
                onOpenReserve = { navController.navigate(Screen.ReserveBalance.route) }
            )
        }

        composable(Screen.Blocked.route) {
            BlockedListScreen(onBack = { navController.popBackStack() })
        }

        composable(Screen.SupportPayments.route) {
            SupportPaymentsScreen(onBack = { navController.popBackStack() })
        }

        composable(Screen.ReserveBalance.route) {
            com.yawmiyati.app.ui.screens.business.ReserveBalanceScreen(onBack = { navController.popBackStack() })
        }

        composable(Screen.JobCreate.route) {
            JobCreateScreen(
                onJobCreated = { navController.popBackStack() },
                onBack       = { navController.popBackStack() }
            )
        }

        composable(
            route = Screen.BusinessAssignment.route,
            arguments = listOf(
                navArgument("assignmentId") { type = NavType.StringType },
                navArgument("workerPhone") { type = NavType.StringType },
                navArgument("assignmentStatus") { type = NavType.StringType }
            )
        ) { backStackEntry ->
            val assignmentId     = backStackEntry.arguments?.getString("assignmentId") ?: return@composable
            val workerPhone      = backStackEntry.arguments?.getString("workerPhone") ?: ""
            val assignmentStatus = backStackEntry.arguments?.getString("assignmentStatus") ?: ""
            BusinessAssignmentDetailScreen(
                assignmentId     = assignmentId,
                workerPhone      = workerPhone,
                assignmentStatus = assignmentStatus,
                onBack           = { navController.popBackStack() },
                onOpenPayment    = { wageId -> navController.navigate(Screen.WagePayment.createRoute(wageId)) }
            )
        }

        composable(Screen.WagePayment.route) { backStackEntry ->
            WagePaymentScreen(
                wageId = backStackEntry.arguments?.getString("wageId") ?: "",
                onBack = { navController.popBackStack() },
                onOpenProfile = { navController.navigate(Screen.BusinessProfile.route) }
            )
        }

        composable(
            route = Screen.JobApplications.route,
            arguments = listOf(navArgument("jobId") { type = NavType.StringType })
        ) { backStackEntry ->
            val jobId = backStackEntry.arguments?.getString("jobId") ?: return@composable
            JobApplicationsScreen(
                jobId = jobId,
                onBack = { navController.popBackStack() },
                onManageAssignment = { assignmentId, workerPhone, assignmentStatus ->
                    navController.navigate(Screen.BusinessAssignment.createRoute(assignmentId, workerPhone, assignmentStatus))
                }
            )
        }

        // ── Admin ────────────────────────────────────────────────────────────────

        // ── «فرص العمل الممتدة», the host ──

        composable(Screen.PlacementCreate.route) {
            PlacementCreateScreen(
                onBack = { navController.popBackStack() },
                onCreated = { id ->
                    navController.navigate(Screen.HostPlacement.createRoute(id)) { popUpTo(Screen.PlacementCreate.route) { inclusive = true } }
                }
            )
        }

        composable(Screen.HostPlacement.route, arguments = listOf(navArgument("placementId") { type = NavType.IntType })) { backStackEntry ->
            val placementId = backStackEntry.arguments?.getInt("placementId") ?: return@composable
            HostPlacementScreen(
                placementId = placementId,
                onBack = { navController.popBackStack() },
                onOpenSeat = { id -> navController.navigate(Screen.HostSeat.createRoute(id)) }
            )
        }

        composable(Screen.HostSeat.route, arguments = listOf(navArgument("seatId") { type = NavType.IntType })) { backStackEntry ->
            val seatId = backStackEntry.arguments?.getInt("seatId") ?: return@composable
            HostSeatScreen(
                seatId = seatId,
                onBack = { navController.popBackStack() },
                onOpenDay = { assignmentId, _, _ -> navController.navigate(Screen.BusinessAssignmentById.createRoute(assignmentId)) },
                onOpenPeriod = { id -> navController.navigate(Screen.PeriodPay.createRoute(id)) }
            )
        }

        composable(Screen.PeriodPay.route, arguments = listOf(navArgument("periodPayId") { type = NavType.IntType })) { backStackEntry ->
            val periodPayId = backStackEntry.arguments?.getInt("periodPayId") ?: return@composable
            PeriodPayScreen(periodPayId = periodPayId, onBack = { navController.popBackStack() })
        }

        composable(Screen.AdminVerification.route) {
            AdminMainScreen(
                onLogout = {
                    navController.navigate(Screen.Login.route) {
                        popUpTo(0) { inclusive = true }
                    }
                }
            )
        }
    }
}

/** Android 13+: asks once for permission to show notifications, after the user has signed in. */
@Composable
private fun NotificationPermissionOnce() {
    if (Build.VERSION.SDK_INT < 33) return
    val context = LocalContext.current
    val prefs = context.getSharedPreferences("push_prefs", Context.MODE_PRIVATE)
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    LaunchedEffect(Unit) {
        val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
            PackageManager.PERMISSION_GRANTED
        if (!granted && !prefs.getBoolean("asked_notifications", false)) {
            prefs.edit().putBoolean("asked_notifications", true).apply()
            launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
}
