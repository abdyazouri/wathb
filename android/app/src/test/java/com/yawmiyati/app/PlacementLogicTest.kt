package com.yawmiyati.app

import com.yawmiyati.app.PlacementFixtures.assignment
import com.yawmiyati.app.PlacementFixtures.periodPay
import com.yawmiyati.app.PlacementFixtures.placement
import com.yawmiyati.app.PlacementFixtures.seat
import com.yawmiyati.app.PlacementFixtures.wage
import com.yawmiyati.app.data.api.ExtensionRequestResponse
import com.yawmiyati.app.viewmodels.AdminRow
import com.yawmiyati.app.viewmodels.PeriodViewer
import com.yawmiyati.app.viewmodels.PlacementLogic
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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
        assertTrue(PlacementLogic.periodMessage(periodPay(status = "DECLARED"))!!.contains("أعلنت الجهة المستضيفة"))  // every status has its sentence
        assertNull(PlacementLogic.periodMessage(periodPay(status = "SOMETHING_NEW")))
    }

    @Test fun `the extension request's state reads for the worker and the host`() {
        fun req(status: String) = ExtensionRequestResponse(id = 4, periodPayId = 31, reasonKind = "BANK_DELAY", fromDueDate = "2027-02-03",
            requestedUntil = "2027-02-10", status = status, deciderDisplay = "المؤسسة", decidedAsDisplay = "مدير البرنامج")
        assertNull(PlacementLogic.extensionMessage(periodPay()))
        assertTrue(PlacementLogic.extensionMessage(periodPay().copy(extensionRequest = req("PENDING")))!!.contains("المؤسسة"))
        assertTrue(PlacementLogic.extensionMessage(periodPay().copy(extensionRequest = req("APPROVED")))!!.contains("مدير البرنامج"))
        assertTrue(PlacementLogic.extensionMessage(periodPay().copy(extensionRequest = req("REFUSED")))!!.contains("٣ فبراير ٢٠٢٧"))  // the date in Arabic, never ISO
        // «قررته المؤسسة», «قرره مشرف وَثْب»: the agreement follows who decided
        assertTrue(PlacementLogic.extensionMessage(periodPay().copy(extensionRequest = req("APPROVED").copy(decidedAs = "INSTITUTION")))!!.contains("(قررته المؤسسة)"))
        assertTrue(PlacementLogic.extensionMessage(periodPay().copy(extensionRequest = req("APPROVED").copy(decidedAs = "WATHB")))!!.contains("(قرره مشرف وَثْب)"))
        assertEquals("", PlacementLogic.decidedBy(null, ""))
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

    // ── the hand run on an iPhone (1 January): what each reader sees ─────────

    @Test fun `every period status reads differently for the worker, the host and the admin`() {
        val statuses = listOf("OPEN", "DUE", "DECLARED", "AWAITING_ACK", "VERIFIED", "DISPUTED", "LATE")
        for (status in statuses) {
            val pp = periodPay(status = status).copy(lateSince = "2027-02-04", transactionReference = "TEST-1001", lateMessage = "", reportHint = "")
            val worker = PlacementLogic.periodMessage(pp, PeriodViewer.WORKER)
            val host = PlacementLogic.periodMessage(pp, PeriodViewer.HOST)
            val admin = PlacementLogic.periodMessage(pp, PeriodViewer.ADMIN)
            assertEquals("every role has a sentence for $status", 3, listOfNotNull(worker, host, admin).size)
            assertEquals("three different sentences for $status", 3, setOf(worker, host, admin).size)
        }
        // the host's late card: since when, the pause, what to record, the missed days
        val late = PlacementLogic.periodMessage(periodPay(status = "LATE").copy(lateSince = "2027-02-04", lateMessage = "يصلك إشعار لتأكيد الاستلام"), PeriodViewer.HOST)!!
        for (word in listOf("منذ ٤ فبراير ٢٠٢٧", "المقعد متوقف", "سجّل الدفع", "لا تُحتسب")) assertTrue(word, late.contains(word))
        assertFalse(late.contains("يصلك إشعار"))  // never the worker's sentence
        assertFalse(late.contains("أبلغ عن مشكلة"))
        // the host's declared card: recorded, with the reference kept left to right, waiting for one confirmation
        val declared = PlacementLogic.periodMessage(periodPay(status = "AWAITING_ACK").copy(transactionReference = "TEST-1001", reportHint = "إن وصلك المبلغ كاملًا أكّده"), PeriodViewer.HOST)!!
        assertTrue(declared.contains("سُجِّل الدفع برقم العملية \u2066TEST-1001\u2069"))
        assertTrue(declared.contains("بانتظار تأكيد العامل"))
        assertFalse(declared.contains("إن وصلك المبلغ"))
        // the worker keeps the server's sentences; the due date stands once on the card (its meta line), never in the sentence too
        assertEquals("إن وصلك المبلغ كاملًا أكّده", PlacementLogic.periodMessage(periodPay(status = "AWAITING_ACK").copy(reportHint = "إن وصلك المبلغ كاملًا أكّده"), PeriodViewer.WORKER))
        for (viewer in PeriodViewer.values()) {
            assertFalse("$viewer DUE", PlacementLogic.periodMessage(periodPay(status = "DUE"), viewer)!!.contains("٣ فبراير ٢٠٢٧"))
            assertFalse("$viewer LATE", PlacementLogic.periodMessage(periodPay(status = "LATE").copy(lateSince = "2027-02-04"), viewer)!!.contains("٣ فبراير ٢٠٢٧"))
        }
        assertTrue(PlacementLogic.periodMessage(periodPay(status = "DUE"), PeriodViewer.HOST)!!.contains("سجّل رقم العملية قبل الموعد"))
    }

    @Test fun `a placement day's heading is the seat calendar's state, and its words never the daily ones`() {
        assertEquals("قادم", PlacementLogic.dayHeading(attended = false, completionStatus = null))
        assertEquals("حضر", PlacementLogic.dayHeading(attended = true, completionStatus = null))
        assertEquals("أتمّ", PlacementLogic.dayHeading(attended = true, completionStatus = "SUBMITTED"))
        assertEquals("مسجَّل", PlacementLogic.dayHeading(attended = true, completionStatus = "CONFIRMED"))
        val words = listOf(PlacementLogic.DayWords.TITLE, PlacementLogic.DayWords.STATUS, PlacementLogic.DayWords.FINISH, PlacementLogic.DayWords.HOST,
            PlacementLogic.DayWords.REQUEST, PlacementLogic.DayWords.SENT, PlacementLogic.DayWords.SENT_TOAST, PlacementLogic.DayWords.HOST_CARD,
            PlacementLogic.DayWords.UPCOMING, PlacementLogic.DayWords.NO_CANCEL_WORKER, PlacementLogic.DayWords.NO_CANCEL_HOST,
            PlacementLogic.DayWords.HOST_CONFIRM, PlacementLogic.DayWords.HOST_RECORD_DIALOG, PlacementLogic.DayWords.HOST_RECORD_TOAST,
            PlacementLogic.DayWords.HOST_WAITING, PlacementLogic.DayWords.HOST_RECORDED_DONE, PlacementLogic.DayWords.HOST_ABSENT,
            PlacementLogic.DayWords.HOST_EXCUSED, PlacementLogic.DayWords.WORKER_ABSENT,
            PlacementLogic.DayWords.upcomingLine("٢ يناير ٢٠٢٧", "٨:٠٠ صباحًا"))
        val dailyWords = listOf(listOf("صاحب", "العمل").joinToString(" "), "المهمة", "\u2014", "أجرك")  // the daily screen's words and its dash
        for (w in words) for (d in dailyWords) assertFalse("$w holds $d", w.contains(d))
        assertTrue(PlacementLogic.DayWords.REQUEST.contains("يُدفع أجره مع الفترة"))
        assertTrue(PlacementLogic.DayWords.HOST_CARD.contains("ويطلب تأكيده"))
        assertEquals("يبدأ ٢ يناير ٢٠٢٧ الساعة ٨:٠٠ صباحًا", PlacementLogic.DayWords.upcomingLine("٢ يناير ٢٠٢٧", "٨:٠٠ صباحًا"))
        assertTrue(PlacementLogic.DayWords.NO_CANCEL_WORKER.contains("«الانسحاب من المقعد»"))
        assertTrue(PlacementLogic.DayWords.NO_CANCEL_HOST.contains("«طلب إنهاء المقعد»"))
    }

    @Test fun `the host's card of a placement day offers a button only where the seat calendar's state allows it`() {
        val act = PlacementLogic::hostDayAction
        assertEquals(PlacementLogic.HostDayAction.NONE, act("UPCOMING", null, null, false, "ACCEPTED"))          // before the work date
        assertEquals(PlacementLogic.HostDayAction.RECORD, act("UPCOMING", null, null, true, "ACCEPTED"))         // the work day: a request the worker confirms
        assertEquals(PlacementLogic.HostDayAction.RECORD, act("ATTENDED", null, null, true, "ACCEPTED"))
        assertEquals(PlacementLogic.HostDayAction.NONE, act("ATTENDED", null, null, false, "ACCEPTED"))          // after the day: the cycle, not the host
        assertEquals(PlacementLogic.HostDayAction.CONFIRM, act("DONE", "SUBMITTED", true, true, "ACTIVE"))
        assertEquals(PlacementLogic.HostDayAction.WAITING_WORKER, act("DONE", "SUBMITTED", false, true, "ACTIVE"))
        assertEquals(PlacementLogic.HostDayAction.RECORDED, act("RECORDED", "CONFIRMED", true, false, "COMPLETED"))
        assertEquals(PlacementLogic.HostDayAction.RECORDED, act("VERIFIED", "CONFIRMED", false, false, "COMPLETED"))
        assertEquals(PlacementLogic.HostDayAction.ABSENT, act("ABSENT", null, null, true, "ACCEPTED"))
        assertEquals(PlacementLogic.HostDayAction.EXCUSED, act("EXCUSED", null, null, false, "ACCEPTED"))
        assertEquals(PlacementLogic.HostDayAction.DISPUTED, act("ATTENDED", "DISPUTED", true, true, "ACTIVE"))
        assertEquals(PlacementLogic.HostDayAction.NONE, act("UPCOMING", null, null, true, "CANCELLED"))
        assertTrue(PlacementLogic.dayClosed("ABSENT")); assertTrue(PlacementLogic.dayClosed("EXCUSED")); assertFalse(PlacementLogic.dayClosed("DONE"))
        assertTrue(PlacementLogic.DayWords.HOST_ABSENT.contains("أن يضيف عذرًا"))
    }

    @Test fun `the programme's name is never prefixed twice`() {
        assertEquals("برنامج التشغيل الممتد (مثال)", PlacementLogic.programmeLine("برنامج التشغيل الممتد (مثال)"))
        assertEquals("برنامج الشتاء", PlacementLogic.programmeLine("الشتاء"))
        assertEquals("برنامج الشتاء", PlacementLogic.programmeLine(" برنامج الشتاء "))
    }

    @Test fun `an applicant who was offered a seat is listed under the seats, not as معروضة`() {
        val apps = listOf(PlacementFixtures.application(1, "PENDING"), PlacementFixtures.application(2, "OFFERED"),
            PlacementFixtures.application(3, "REJECTED"), PlacementFixtures.application(4, "WITHDRAWN"))
        assertEquals(listOf(1, 3, 4), PlacementLogic.applicantsShown(apps).map { it.id })
        assertEquals(1, PlacementLogic.applicantsUnderSeats(apps))
        assertEquals(0, PlacementLogic.applicantsUnderSeats(emptyList()))
    }

    @Test fun `a seat with no day yet names its first working day`() {
        val terms = mapOf("start_date" to "2027-01-01", "end_date" to "2027-03-31", "working_weekdays" to listOf(6.0, 0.0, 1.0, 2.0, 3.0),
            "start_time" to "08:00:00", "end_time" to "14:00:00", "pay_period" to "MONTH", "pay_grace_days" to 3.0)
        val seat = seat(status = "ACTIVE").copy(termsSnapshot = terms)
        // accepted on Friday 1 January: the first day is Sunday 3 January
        assertEquals("أول يوم عمل: الأحد ٣ يناير. تظهر أيامك هنا يومًا بيوم.", PlacementLogic.firstDayLine(seat, LocalDate.of(2027, 1, 1)))
        // before the start: the start's first working day
        assertEquals(LocalDate.of(2027, 1, 3), PlacementLogic.firstWorkingDay("2027-01-01", "2027-03-31", listOf(6, 0, 1, 2, 3), LocalDate.of(2026, 12, 20)))
        // every day works: today
        assertEquals(LocalDate.of(2027, 1, 1), PlacementLogic.firstWorkingDay("2026-12-01", "2027-03-31", (0..6).toList(), LocalDate.of(2027, 1, 1)))
        assertNull(PlacementLogic.firstWorkingDay("2026-12-01", "2026-12-31", (0..6).toList(), LocalDate.of(2027, 1, 1)))  // ended
        assertEquals(listOf(6, 0, 1, 2, 3), PlacementLogic.seatWeekdays(seat))
        assertEquals(3, PlacementLogic.seatGraceDays(seat))
        assertTrue(PlacementLogic.firstDayLine(seat(status = "ACTIVE"), LocalDate.of(2027, 1, 1)).contains("تاريخ البداية"))  // no terms
    }

    @Test fun `the consent dialog has one title and flowing paragraphs`() {
        val text = "رفع مستند المؤهل\n\nالمستند الذي ترفعه يُحفظ في تطبيق وَثْب، ولا يراه إلا:\n١. أعضاء المؤسسة.\n٢. فريق وَثْب.\n\nلا يراه أبدًا: المنشآت،\nولا المانحون."
        val (title, body) = PlacementLogic.consentParts("رفع مستند المؤهل", text)
        assertEquals("رفع مستند المؤهل", title)
        assertEquals("المستند الذي ترفعه يُحفظ في تطبيق وَثْب، ولا يراه إلا: ١. أعضاء المؤسسة. ٢. فريق وَثْب.\n\nلا يراه أبدًا: المنشآت، ولا المانحون.", body)
        assertFalse(body.startsWith("رفع مستند"))
        assertEquals("نص بلا عنوان", PlacementLogic.consentParts("الظهور للمؤسسات كمرشَّح", "نص بلا عنوان").second)
    }

    @Test fun `the admin's list shows one row per disputed period and one per ordinary day`() {
        val period = periodPay(id = 31, status = "DISPUTED")
        val items = listOf("w1" to "day", "w2" to "period", "w3" to "period", "w4" to "day", "w5" to "period")
        val rows = PlacementLogic.groupByPeriod(items, { it.first }, { id -> if (items.first { it.first == id }.second == "period") period else null })
        assertEquals(3, rows.size)
        assertTrue(rows[0] is AdminRow.Single)
        val grouped = rows[1] as AdminRow.Period
        assertEquals(31, grouped.pay.id)
        assertEquals(listOf("w2", "w3", "w5"), grouped.items.map { it.first })
        assertEquals("w4", (rows[2] as AdminRow.Single).item.first)
        assertTrue(PlacementLogic.groupByPeriod(emptyList<String>(), { it }, { null }).isEmpty())
    }
}
