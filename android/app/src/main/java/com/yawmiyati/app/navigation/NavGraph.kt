package com.yawmiyati.app.navigation

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.yawmiyati.app.YawmiyatiApp
import com.yawmiyati.app.data.auth.SessionEventBus
import com.yawmiyati.app.data.push.PushRouting
import com.yawmiyati.app.data.push.PushTarget
import com.yawmiyati.app.ui.screens.NotificationsScreen
import com.yawmiyati.app.ui.screens.admin.AdminMainScreen
import com.yawmiyati.app.ui.screens.auth.ConsentScreen
import com.yawmiyati.app.ui.screens.auth.LoginScreen
import com.yawmiyati.app.ui.screens.auth.RegisterScreen
import com.yawmiyati.app.ui.screens.business.BusinessAssignmentDetailScreen
import com.yawmiyati.app.ui.screens.business.BusinessMainScreen
import com.yawmiyati.app.ui.screens.business.BusinessProfileScreen
import com.yawmiyati.app.ui.screens.business.JobApplicationsScreen
import com.yawmiyati.app.ui.screens.business.JobCreateScreen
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

/** Routes where nobody is signed in yet (or the saved session is still locked). */
private val signedOutRoutes = setOf(Screen.Login.route, Screen.Unlock.route, Screen.Consent.route)

@Composable
fun YawmiyatiNavGraph(pendingPush: PushTarget? = null, onPushHandled: () -> Unit = {}) {
    val navController = rememberNavController()
    val tokenManager = YawmiyatiApp.instance.tokenManager
    val currentRoute = navController.currentBackStackEntryAsState().value?.destination?.route
    val signedIn = currentRoute != null && currentRoute !in signedOutRoutes &&
        !currentRoute.startsWith(Screen.Register.route)

    // A tapped push opens its screen once someone is signed in (after the lock screen if it is on).
    LaunchedEffect(pendingPush, signedIn) {
        val target = pendingPush ?: return@LaunchedEffect
        if (!signedIn) return@LaunchedEffect
        PushRouting.routeFor(tokenManager.getRole(), target)
            ?.takeIf { it != currentRoute }
            ?.let { navController.navigate(it) { launchSingleTop = true } }
        onPushHandled()
    }

    if (signedIn) NotificationPermissionOnce()

    val homeRoute = when (tokenManager.getRole()) {
        "WORKER"   -> Screen.WorkerHome.route
        "BUSINESS" -> Screen.BusinessHome.route
        "ADMIN"    -> Screen.AdminVerification.route
        else       -> Screen.Login.route
    }
    val startDestination = startRouteFor(tokenManager.isLoggedIn(), tokenManager.isBiometricLoginEnabled(), homeRoute)

    LaunchedEffect(Unit) {
        SessionEventBus.sessionExpired.collect {
            navController.navigate(Screen.Login.route) {
                popUpTo(0) { inclusive = true }
            }
        }
    }

    NavHost(navController = navController, startDestination = startDestination) {

        composable(Screen.Login.route) {
            LoginScreen(
                onLoginSuccess = { role ->
                    val dest = when (role) {
                        "WORKER"   -> Screen.WorkerHome.route
                        "BUSINESS" -> Screen.BusinessHome.route
                        "ADMIN"    -> Screen.AdminVerification.route
                        else       -> Screen.Login.route
                    }
                    navController.navigate(dest) {
                        popUpTo(Screen.Login.route) { inclusive = true }
                    }
                },
                onNavigateToRegister = { navController.navigate(Screen.Consent.route) }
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
            arguments = listOf(navArgument("cv") { type = NavType.IntType; defaultValue = 1 })
        ) { backStackEntry ->
            val consentVersion = backStackEntry.arguments?.getInt("cv") ?: 1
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

        composable(Screen.WorkerHome.route) {
            WorkerMainScreen(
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
                }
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
                onBack           = { navController.popBackStack() }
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
                onNavigate = { model, id ->
                    when (model) {
                        "JobListing" -> navController.navigate(Screen.JobDetail.createRoute(id))
                        else -> {}
                    }
                }
            )
        }

        // ── Business ────────────────────────────────────────────────────────────

        composable(Screen.BusinessHome.route) {
            BusinessMainScreen(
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
                onNavigate = { model, id ->
                    when (model) {
                        "JobListing" -> navController.navigate(Screen.JobApplications.createRoute(id))
                        else -> {}
                    }
                }
            )
        }

        composable(Screen.BusinessProfile.route) {
            val authVm: com.yawmiyati.app.viewmodels.AuthViewModel = androidx.lifecycle.viewmodel.compose.viewModel()
            val navigateToLogin = {
                navController.navigate(Screen.Login.route) { popUpTo(0) { inclusive = true } }
            }
            BusinessProfileScreen(
                onBack    = { navController.popBackStack() },
                onLogout  = { authVm.logout(); navigateToLogin() }
            )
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
