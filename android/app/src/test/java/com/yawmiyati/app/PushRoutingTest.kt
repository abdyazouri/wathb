package com.yawmiyati.app

import com.yawmiyati.app.data.push.HomeTab
import com.yawmiyati.app.data.push.NotificationDestination
import com.yawmiyati.app.data.push.NotificationDestination.Home
import com.yawmiyati.app.data.push.NotificationDestination.Route
import com.yawmiyati.app.data.push.PushRouting
import com.yawmiyati.app.data.push.PushTarget
import com.yawmiyati.app.navigation.Screen
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Where a tapped notification leads (push and in-app list): by type first, then by related object. */
class PushRoutingTest {
    private fun dest(role: String?, model: String, id: String = "abc", type: String? = null): NotificationDestination? =
        PushRouting.destinationFor(role, PushTarget(model, id, type))

    private fun route(r: String) = Route(r)

    // ── by related object (older pushes without a type, and other known types) ──

    @Test fun workerOpensTheJobOrTheNotifications() {
        assertEquals(route(Screen.JobDetail.createRoute("abc")), dest("WORKER", "JobListing"))
        assertEquals(route(Screen.WorkerNotifications.route), dest("WORKER", "Assignment"))
        assertEquals(route(Screen.WorkerNotifications.route), dest("WORKER", "JobListing", id = ""))
    }

    @Test fun businessOpensApplicantsPaymentOrTheNotifications() {
        assertEquals(route(Screen.JobApplications.createRoute("abc")), dest("BUSINESS", "JobListing"))
        assertEquals(route(Screen.WagePayment.createRoute("abc")), dest("BUSINESS", "WageObligation"))
        assertEquals(route(Screen.BusinessNotifications.route), dest("BUSINESS", "Dispute"))
        assertEquals(route(Screen.BusinessNotifications.route), dest("BUSINESS", "WageObligation", id = ""))
    }

    // ── «فرص العمل الممتدة»: the placement objects reuse the existing notification types ──

    @Test fun placementNotificationsOpenThePlacementOrTheSeat() {
        assertEquals(route(Screen.PlacementDetail.createRoute(5)), dest("WORKER", "Placement", id = "5", type = "JOB_OFFER"))
        assertEquals(route(Screen.PlacementDetail.createRoute(5)), dest("WORKER", "PlacementApplication", id = "5", type = "APPLICATION_REJECTED"))
        assertEquals(route(Screen.Seat.createRoute(21)), dest("WORKER", "PlacementSeat", id = "21", type = "WORKER_ABSENCE"))
        assertEquals(route(Screen.Seat.createRoute(21)), dest("WORKER", "PlacementSeat", id = "21"))
        assertEquals(route(Screen.HostPlacement.createRoute(5)), dest("BUSINESS", "Placement", id = "5", type = "APPLICATION_ACCEPTED"))
        assertEquals(route(Screen.HostSeat.createRoute(21)), dest("BUSINESS", "PlacementSeat", id = "21", type = "ASSIGNMENT_CANCELLED"))
        // A period's pay: the host transfers it; the worker confirms it from the seat under «شغلي».
        assertEquals(route(Screen.PeriodPay.createRoute(31)), dest("BUSINESS", "PeriodPay", id = "31", type = "WAGE_DUE"))
        assertEquals(Home(HomeTab.MY_WORK), dest("WORKER", "PeriodPay", id = "31", type = "PAYMENT_DECLARED"))
        assertEquals(Home(HomeTab.MY_WORK), dest("WORKER", "PayExtensionRequest", id = "4", type = "WAGE_DUE"))
        assertEquals(route(Screen.BusinessNotifications.route), dest("BUSINESS", "PayExtensionRequest", id = "4", type = "ADMIN_ANNOUNCEMENT"))
        // A broken id falls back to the list; an admin is never routed into the apps' placement screens.
        assertEquals(route(Screen.WorkerNotifications.route), dest("WORKER", "PlacementSeat", id = "x"))
        assertEquals(route(Screen.AdminVerification.route), dest("ADMIN", "PeriodPay", id = "31", type = "WAGE_DUE"))
    }

    @Test fun businessOpensSupportPaymentsListWithOrWithoutId() {
        assertEquals(route(Screen.SupportPayments.route), dest("BUSINESS", "SupportPayment", id = "12"))
        assertEquals(route(Screen.SupportPayments.route), dest("BUSINESS", "SupportPayment", id = ""))
        assertEquals("support_payments", Screen.SupportPayments.route)
    }

    @Test fun supportPaymentPushIsOnlyForBusiness() {
        assertEquals(route(Screen.WorkerNotifications.route), dest("WORKER", "SupportPayment", id = "12"))
        assertEquals(route(Screen.AdminVerification.route), dest("ADMIN", "SupportPayment", id = "12"))
        assertNull(dest(null, "SupportPayment", id = "12"))
    }

    @Test fun adminOpensHomeAndSignedOutOpensNothing() {
        assertEquals(route(Screen.AdminVerification.route), dest("ADMIN", "JobListing"))
        assertEquals(route(Screen.AdminVerification.route), dest("ADMIN", "", type = "PASSWORD_CHANGED"))
        assertNull(dest(null, "JobListing"))
        assertNull(dest(null, "", type = "PASSWORD_CHANGED"))
    }

    @Test fun otherKnownTypesKeepTheirRoutes() {
        assertEquals(route(Screen.JobDetail.createRoute("abc")), dest("WORKER", "JobListing", type = "JOB_OFFER"))
        assertEquals(route(Screen.JobApplications.createRoute("abc")), dest("BUSINESS", "JobListing", type = "JOB_CANCELLED"))
        assertEquals(route(Screen.WagePayment.createRoute("abc")), dest("BUSINESS", "WageObligation", type = "WAGE_UNPAID_3D"))
        assertEquals(route(Screen.WorkerNotifications.route), dest("WORKER", "", id = "", type = "ADMIN_ANNOUNCEMENT"))
    }

    // ── by notification type ──

    @Test fun supportPaymentTypesOpenSupportPayments() {
        assertEquals(route(Screen.SupportPayments.route), dest("BUSINESS", "SupportPayment", id = "7", type = "SUPPORT_PAYMENT_RECORDED"))
        assertEquals(route(Screen.SupportPayments.route), dest("BUSINESS", "Programme", id = "3", type = "DAILY_SUPPORT_PAID"))
        assertEquals(route(Screen.SupportPayments.route), dest("BUSINESS", "", id = "", type = "DAILY_SUPPORT_PAID"))
        assertEquals(route(Screen.WorkerNotifications.route), dest("WORKER", "Programme", id = "3", type = "DAILY_SUPPORT_PAID"))
    }

    @Test fun supportedOpportunityTypesOpenTheJobsList() {
        assertEquals(Home(HomeTab.JOBS), dest("BUSINESS", "Programme", id = "3", type = "FUND_WEEK_ACTIVATED"))
        assertEquals(Home(HomeTab.JOBS), dest("WORKER", "WeeklyCheck", id = "9", type = "SUPPORTED_OPPORTUNITIES"))
        assertEquals(Home(HomeTab.JOBS), dest("WORKER", "", id = "", type = "FUND_WEEK_ACTIVATED"))
    }

    @Test fun absenceAndWageRemindersOpenTheAssignment() {
        assertEquals(route(Screen.WorkerAssignmentById.createRoute("a1")), dest("WORKER", "Assignment", id = "a1", type = "WORKER_ABSENCE"))
        assertEquals(route(Screen.WorkerAssignmentById.createRoute("a1")), dest("WORKER", "Assignment", id = "a1", type = "WAGE_REMINDER_1D"))
        assertEquals(route(Screen.BusinessAssignmentById.createRoute("a1")), dest("BUSINESS", "Assignment", id = "a1", type = "WAGE_UNPAID_1D"))
        assertEquals("worker_assignment_by_id/a1", Screen.WorkerAssignmentById.createRoute("a1"))
        assertEquals("business_assignment_by_id/a1", Screen.BusinessAssignmentById.createRoute("a1"))
    }

    @Test fun wageRemindersAboutAWageOpenTheWage() {
        assertEquals(route(Screen.WagePayment.createRoute("w1")), dest("BUSINESS", "WageObligation", id = "w1", type = "WAGE_UNPAID_1D"))
        assertEquals(Home(HomeTab.MY_WORK), dest("WORKER", "WageObligation", id = "w1", type = "WAGE_REMINDER_1D"))
    }

    @Test fun assignmentTypesWithoutAnIdOpenTheNotifications() {
        assertEquals(route(Screen.WorkerNotifications.route), dest("WORKER", "Assignment", id = "", type = "WORKER_ABSENCE"))
        assertEquals(route(Screen.BusinessNotifications.route), dest("BUSINESS", "", id = "", type = "WAGE_UNPAID_1D"))
    }

    @Test fun passwordChangedOpensTheAccount() {
        assertEquals(Home(HomeTab.ACCOUNT), dest("WORKER", "", id = "", type = "PASSWORD_CHANGED"))
        assertEquals(Home(HomeTab.ACCOUNT), dest("BUSINESS", "", id = "", type = "PASSWORD_CHANGED"))
    }

    @Test fun unknownTypesOpenTheNotifications() {
        assertEquals(route(Screen.WorkerNotifications.route), dest("WORKER", "JobListing", type = "SOMETHING_NEW"))
        assertEquals(route(Screen.BusinessNotifications.route), dest("BUSINESS", "SupportPayment", type = "SOMETHING_NEW"))
    }

    @Test fun blankTypeFallsBackToTheRelatedObject() {
        assertEquals(route(Screen.JobDetail.createRoute("abc")), dest("WORKER", "JobListing", type = ""))
    }

    @Test fun everyRoutedTypeIsKnown() {
        listOf(
            "SUPPORT_PAYMENT_RECORDED", "DAILY_SUPPORT_PAID", "FUND_WEEK_ACTIVATED", "SUPPORTED_OPPORTUNITIES",
            "WORKER_ABSENCE", "WAGE_REMINDER_1D", "WAGE_UNPAID_1D", "PASSWORD_CHANGED",
            "WAGE_WALLET_CHANGED", "PAYEE_WALLET_CHANGED", "DAILY_SUPPORT_REMINDER", "SUPPORT_PAYMENT_REMINDER",
        ).forEach { assertTrue(it, it in PushRouting.KNOWN_TYPES) }
    }

    @Test fun theReservedBalanceTypesOpenItForTheBusiness() {
        listOf("RESERVE_REQUEST", "RESERVE_SEAT_FUNDED", "RESERVE_SEAT_LOST", "RESERVE_WEEK_NOT_RUNNING",
            "RESERVE_TOPUP", "RESERVE_REFUND").forEach {
            assertTrue(it, it in PushRouting.KNOWN_TYPES)
            assertEquals(it, route(Screen.ReserveBalance.route), dest("BUSINESS", "ReserveSeat", "4", type = it))
            assertEquals(it, route(Screen.WorkerNotifications.route), dest("WORKER", "ReserveSeat", "4", type = it))
        }
        assertTrue("RESERVE_SHORT" in PushRouting.KNOWN_TYPES)
    }

    @Test fun theWalletAndSupportReminders() {
        assertEquals(route(Screen.SupportPayments.route), dest("BUSINESS", "SupportPayment", "7", type = "SUPPORT_PAYMENT_REMINDER"))
        assertEquals(route(Screen.SupportPayments.route), dest("BUSINESS", "Programme", "3", type = "DAILY_SUPPORT_REMINDER"))
        assertEquals(Home(HomeTab.ACCOUNT), dest("WORKER", "WorkerProfile", "9", type = "WAGE_WALLET_CHANGED"))
        assertEquals(route(Screen.BusinessAssignmentById.createRoute("a-1")),
            dest("BUSINESS", "Assignment", "a-1", type = "PAYEE_WALLET_CHANGED"))
    }
}
