package com.yawmiyati.app

import com.yawmiyati.app.data.push.NotificationDestination.Route
import com.yawmiyati.app.data.push.PushRouting
import com.yawmiyati.app.data.push.PushTarget
import com.yawmiyati.app.navigation.Screen
import com.yawmiyati.app.viewmodels.ApplicantActions
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The admin acting for a business on applicants: the same actions as the business, and the business's notification
 *  opens the applicants. */
class AdminApplicantsTest {
    @Test fun `the same actions as the business`() {
        assertEquals(listOf("offer", "reject"), ApplicantActions.forStatus("PENDING"))
        assertEquals(listOf("reject"), ApplicantActions.forStatus("OFFERED"))
        assertTrue(ApplicantActions.forStatus("ACCEPTED").isEmpty())
        assertEquals("سحب العرض", ApplicantActions.label("reject", "OFFERED"))
        assertEquals("رفض", ApplicantActions.label("reject", "PENDING"))
    }

    @Test fun `the business's notification opens the applicants`() {
        assertTrue("APPLICANT_DECIDED_BY_ADMIN" in PushRouting.KNOWN_TYPES)
        assertEquals(Route(Screen.JobApplications.createRoute("j-1")),
            PushRouting.destinationFor("BUSINESS", PushTarget("JobListing", "j-1", "APPLICANT_DECIDED_BY_ADMIN")))
    }
}
