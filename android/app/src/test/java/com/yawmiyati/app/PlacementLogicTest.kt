package com.yawmiyati.app

import com.yawmiyati.app.PlacementFixtures.assignment
import com.yawmiyati.app.PlacementFixtures.periodPay
import com.yawmiyati.app.PlacementFixtures.placement
import com.yawmiyati.app.PlacementFixtures.seat
import com.yawmiyati.app.PlacementFixtures.wage
import com.yawmiyati.app.data.api.ExtensionRequestResponse
import com.yawmiyati.app.viewmodels.PlacementLogic
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The screens' pure decisions: what is listed where, and what the worker or host reads. */
class PlacementLogicTest {

    @Test fun `المهام keeps the daily tasks apart from the generated placement days`() {
        val all = listOf(assignment("d1"), assignment("p1", placementSeatId = 21), assignment("d2"), assignment("p2", placementSeatId = 22))
        val split = PlacementLogic.splitTasks(all)
        assertEquals(listOf("d1", "d2"), split.daily.map { it.id })
        assertEquals(listOf("p1", "p2"), split.placement.map { it.id })
        // Without placements nothing moves: the list is exactly as today.
        val plain = listOf(assignment("d1"), assignment("d2"))
        assertEquals(plain, PlacementLogic.splitTasks(plain).daily)
        assertTrue(PlacementLogic.splitTasks(plain).placement.isEmpty())
    }

    @Test fun `a generated day's wage is never listed day by day`() {
        val wages = listOf(wage("w1", "d1"), wage("w2", "p1"), wage("w3", "d2"))
        assertEquals(listOf("w1", "w3"), PlacementLogic.dailyWages(wages, setOf("p1")).map { it.id })
        assertEquals(wages, PlacementLogic.dailyWages(wages, emptySet()))
    }

    @Test fun `طلباتي shows only the placements the worker applied to or was seated in`() {
        val mine = PlacementLogic.mine(listOf(placement(1), placement(2, application = PlacementFixtures.application()), placement(3, seat = seat())))
        assertEquals(listOf(2, 3), mine.map { it.id })
    }

    @Test fun `weekday names read Saturday to Friday in Arabic`() {
        assertEquals("السبت، الأحد، الاثنين", PlacementLogic.weekdayNames(listOf(0, 6, 5)))
        assertEquals("", PlacementLogic.weekdayNames(emptyList()))
    }

    @Test fun `the seat message is clear for a paused seat, the server's late sentence first`() {
        val paused = seat(status = "PAUSED_UNPAID")
        assertEquals("تأخر أجر يناير", PlacementLogic.seatMessage(paused, listOf(periodPay(status = "LATE", lateMessage = "تأخر أجر يناير"))))
        val fallback = PlacementLogic.seatMessage(paused, emptyList())!!
        assertTrue(fallback.contains("توقف المقعد"))
        assertTrue(PlacementLogic.seatMessage(seat(status = "OFFERED"), emptyList())!!.contains("مرة واحدة"))
        assertNull(PlacementLogic.seatMessage(seat(status = "ACTIVE"), emptyList()))
        assertTrue(PlacementLogic.seatMessage(seat(status = "WITHDRAWN").copy(endReason = "سفر"), emptyList())!!.contains("سفر"))
    }

    @Test fun `the period message follows the status, late pay and awaiting confirmation first`() {
        assertEquals("تأخر", PlacementLogic.periodMessage(periodPay(status = "LATE", lateMessage = "تأخر")))
        assertTrue(PlacementLogic.periodMessage(periodPay(status = "LATE"))!!.contains("تأخر أجر هذه الفترة"))
        assertTrue(PlacementLogic.periodMessage(periodPay(status = "AWAITING_ACK"))!!.contains("مرة واحدة"))
        assertTrue(PlacementLogic.periodMessage(periodPay(status = "DISPUTED"))!!.contains("مشرف وَثْب"))
        assertTrue(PlacementLogic.periodMessage(periodPay(status = "VERIFIED"))!!.contains("موثّقة"))
        assertNull(PlacementLogic.periodMessage(periodPay(status = "DECLARED")))
    }

    @Test fun `the extension request's state reads for the worker and the host`() {
        fun req(status: String) = ExtensionRequestResponse(id = 4, periodPayId = 31, reasonKind = "BANK_DELAY", fromDueDate = "2027-02-03",
            requestedUntil = "2027-02-10", status = status, deciderDisplay = "المؤسسة", decidedAsDisplay = "مدير البرنامج")
        assertNull(PlacementLogic.extensionMessage(periodPay()))
        assertTrue(PlacementLogic.extensionMessage(periodPay().copy(extensionRequest = req("PENDING")))!!.contains("المؤسسة"))
        assertTrue(PlacementLogic.extensionMessage(periodPay().copy(extensionRequest = req("APPROVED")))!!.contains("مدير البرنامج"))
        assertTrue(PlacementLogic.extensionMessage(periodPay().copy(extensionRequest = req("REFUSED")))!!.contains("2027-02-03"))
        assertTrue(PlacementLogic.extensionMessage(periodPay().copy(extensionRequest = req("REROUTED")))!!.contains("مدير البرنامج"))
    }

    @Test fun `the extension date must be after the current due date and within the server's maximum`() {
        assertEquals(PlacementLogic.UNTIL_REQUIRED, PlacementLogic.extensionDateError("", "2027-02-03", 14))
        assertEquals(PlacementLogic.UNTIL_REQUIRED, PlacementLogic.extensionDateError(null, "2027-02-03", 14))
        assertEquals(PlacementLogic.UNTIL_NOT_AFTER, PlacementLogic.extensionDateError("2027-02-03", "2027-02-03", 14))
        assertEquals(PlacementLogic.UNTIL_NOT_AFTER, PlacementLogic.extensionDateError("2027-01-20", "2027-02-03", 14))
        assertNull(PlacementLogic.extensionDateError("2027-02-17", "2027-02-03", 14))  // exactly the maximum
        assertEquals(PlacementLogic.tooLong(14), PlacementLogic.extensionDateError("2027-02-18", "2027-02-03", 14))
        assertEquals(PlacementLogic.tooLong(7), PlacementLogic.extensionDateError("2027-02-11", "2027-02-03", 7))
        assertNull(PlacementLogic.extensionDateError("2027-02-10", "2027-02-03T00:00:00", 14))  // a datetime due date is read by its date
    }

    @Test fun `the placement form is checked before the server`() {
        fun err(title: String = "مساعد", start: String = "2027-01-03", end: String = "2027-03-31", days: List<Int> = listOf(0, 1),
                from: String = "08:00", to: String = "15:00", wage: Long? = 80, seats: Int? = 1) =
            PlacementLogic.placementFormError(title, start, end, days, from, to, wage, seats)
        assertNull(err())
        assertEquals("اكتب عنوان فرصة العمل الممتدة.", err(title = " "))
        assertEquals("اختر تاريخي البداية والنهاية.", err(end = ""))
        assertTrue(err(end = "2027-01-02")!!.contains("تاريخ النهاية"))
        assertTrue(err(days = emptyList())!!.contains("يوم عمل"))
        assertTrue(err(to = "08:00")!!.contains("وقت الانتهاء"))
        assertTrue(err(wage = 0)!!.contains("الأجر اليومي"))
        assertTrue(err(seats = 0)!!.contains("المقاعد"))
        assertTrue(err(seats = 201)!!.contains("المقاعد"))
    }
}
