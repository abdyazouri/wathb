package com.yawmiyati.app

import com.yawmiyati.app.data.push.PushRouting
import com.yawmiyati.app.data.push.PushTarget
import com.yawmiyati.app.navigation.Screen
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PushRoutingTest {
    private fun route(role: String?, model: String, id: String = "abc") = PushRouting.routeFor(role, PushTarget(model, id))

    @Test fun workerOpensTheJobOrTheNotifications() {
        assertEquals(Screen.JobDetail.createRoute("abc"), route("WORKER", "JobListing"))
        assertEquals(Screen.WorkerNotifications.route, route("WORKER", "Assignment"))
        assertEquals(Screen.WorkerNotifications.route, route("WORKER", "JobListing", id = ""))
    }

    @Test fun businessOpensApplicantsPaymentOrTheNotifications() {
        assertEquals(Screen.JobApplications.createRoute("abc"), route("BUSINESS", "JobListing"))
        assertEquals(Screen.WagePayment.createRoute("abc"), route("BUSINESS", "WageObligation"))
        assertEquals(Screen.BusinessNotifications.route, route("BUSINESS", "Dispute"))
        assertEquals(Screen.BusinessNotifications.route, route("BUSINESS", "WageObligation", id = ""))
    }

    @Test fun businessOpensSupportPaymentsListWithOrWithoutId() {
        assertEquals(Screen.SupportPayments.route, route("BUSINESS", "SupportPayment", id = "12"))
        assertEquals(Screen.SupportPayments.route, route("BUSINESS", "SupportPayment", id = ""))
        assertEquals("support_payments", Screen.SupportPayments.route)
    }

    @Test fun supportPaymentPushIsOnlyForBusiness() {
        assertEquals(Screen.WorkerNotifications.route, route("WORKER", "SupportPayment", id = "12"))
        assertEquals(Screen.AdminVerification.route, route("ADMIN", "SupportPayment", id = "12"))
        assertNull(route(null, "SupportPayment", id = "12"))
    }

    @Test fun adminOpensHomeAndSignedOutOpensNothing() {
        assertEquals(Screen.AdminVerification.route, route("ADMIN", "JobListing"))
        assertNull(route(null, "JobListing"))
    }
}
