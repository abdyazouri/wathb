package com.yawmiyati.app

import com.yawmiyati.app.data.api.JobListingResponse
import com.yawmiyati.app.viewmodels.AdminBusinessActions
import com.yawmiyati.app.viewmodels.AdminJobFilter
import com.yawmiyati.app.viewmodels.JobFormInput
import com.yawmiyati.app.viewmodels.isDraft
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Admin job filters, business status actions and the shared job form (same rules as the iPhone app). */
class AdminJobFiltersTest {

    private fun job(status: String) = JobListingResponse(
        id = "j-$status", title = "مساعد مطبخ", description = "", businessName = "Biz",
        businessVerificationStatus = "APPROVED", locationCity = "غزة", locationAddress = "شارع",
        workDate = "2026-12-01", startTime = "08:00:00", endTime = "16:00:00", numWorkersNeeded = 2,
        requiredSkills = "", wageAmount = 6000, wageCurrency = "ILS", wageBasis = "PER_DAY",
        wageDisplay = "60 ILS", paymentMethod = "JAWWAL_PAY", attendanceRequirements = "",
        cancellationPolicy = "", additionalConditions = "", status = status, isFunded = false,
        publishedAt = null, version = 1, createdAt = "2026-11-28T10:00:00Z",
    )

    private val allStatuses = listOf("DRAFT", "PENDING_REVIEW", "PUBLISHED", "FILLED", "IN_PROGRESS", "COMPLETED", "CANCELLED")

    @Test
    fun `filters send the server statuses`() {
        assertNull(AdminJobFilter.ALL.query)
        assertEquals("PUBLISHED,FILLED,IN_PROGRESS", AdminJobFilter.ACTIVE.query)
        assertEquals("PUBLISHED", AdminJobFilter.PUBLISHED.query)
        assertEquals("IN_PROGRESS", AdminJobFilter.IN_PROGRESS.query)
        assertEquals("COMPLETED", AdminJobFilter.COMPLETED.query)
        assertEquals("DRAFT,PENDING_REVIEW", AdminJobFilter.DRAFTS.query)
        assertEquals("CANCELLED", AdminJobFilter.CANCELLED.query)
    }

    @Test
    fun `filters match locally like on the server`() {
        val jobs = allStatuses.map(::job)
        assertEquals(7, jobs.count(AdminJobFilter.ALL::matches))
        assertEquals(listOf("PUBLISHED", "FILLED", "IN_PROGRESS"), jobs.filter(AdminJobFilter.ACTIVE::matches).map { it.status })
        assertEquals(listOf("DRAFT", "PENDING_REVIEW"), jobs.filter { it.isDraft }.map { it.status })
        assertEquals(listOf("الكل", "فعّالة", "منشورة", "قيد التنفيذ", "منتهية", "مسودات", "ملغاة"),
            AdminJobFilter.entries.map { it.title })
    }

    @Test
    fun `only actions that change the business status`() {
        assertEquals(listOf("approve", "reject"), AdminBusinessActions.forStatus("PENDING").map { it.first })
        assertEquals(listOf("suspend"), AdminBusinessActions.forStatus("APPROVED").map { it.first })
        assertEquals(listOf("approve"), AdminBusinessActions.forStatus("REJECTED").map { it.first })
        assertEquals(listOf("approve" to "إعادة التفعيل"), AdminBusinessActions.forStatus("SUSPENDED"))
        assertFalse(AdminBusinessActions.needsReason("approve"))
        assertTrue(AdminBusinessActions.needsReason("reject"))
        assertTrue(AdminBusinessActions.needsReason("suspend"))
    }

    @Test
    fun `job form builds the same request for business and admin`() {
        val request = JobFormInput(
            title = "  مساعد مطبخ ", description = " تحضير ", locationAddress = " شارع الجلاء ",
            locationCity = " غزة ", workDate = "2026-12-01", startTime = "08:00", endTime = "16:00",
            numWorkers = 2, wageAmountIls = 60, wageBasis = "PER_HOUR",
        ).toRequest()
        assertEquals("مساعد مطبخ", request.title)
        assertEquals("غزة", request.locationCity)
        assertEquals(6000L, request.wageAmount)
        assertEquals("ILS", request.wageCurrency)
        assertEquals("PER_HOUR", request.wageBasis)
        assertEquals(2, request.numWorkersNeeded)
    }
}
