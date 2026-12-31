package com.yawmiyati.app

import com.yawmiyati.app.data.api.AppRulesPayload
import com.yawmiyati.app.data.api.AssignmentResponse
import com.yawmiyati.app.data.api.PeriodPayDayResponse
import com.yawmiyati.app.data.api.PeriodPayResponse
import com.yawmiyati.app.data.api.PlacementApplicationResponse
import com.yawmiyati.app.data.api.PlacementResponse
import com.yawmiyati.app.data.api.PlacementsRules
import com.yawmiyati.app.data.api.RuleOption
import com.yawmiyati.app.data.api.SeatDayResponse
import com.yawmiyati.app.data.api.SeatResponse
import com.yawmiyati.app.data.api.WageObligationResponse

/** Shared fixtures of «فرص العمل الممتدة» for the tests below (the server's shapes, docs/PLACEMENTS.md). */
object PlacementFixtures {
    /** GET app/rules/ on a server where placements are on: the `placements` object exists. */
    val rulesOn = AppRulesPayload(
        lists = mapOf("category" to listOf(RuleOption("FOOD", "طعام"))),
        placements = PlacementsRules(
            lists = mapOf(
                "excuse_kind" to listOf(RuleOption("SICK", "مرض"), RuleOption("OTHER", "أخرى")),
                "extension_reason" to listOf(RuleOption("BANK_DELAY", "تأخر البنك"), RuleOption("TECHNICAL", "عطل تقني")),
                "pay_period" to listOf(RuleOption("MONTH", "شهر")),
            ),
            defaults = mapOf("max_extension_days" to 14, "pay_grace_days" to 3, "pay_period" to "MONTH"),
        ),
    )

    /** The same server with PLACEMENTS_ENABLED off: no `placements` key at all. */
    val rulesOff = AppRulesPayload(lists = mapOf("category" to listOf(RuleOption("FOOD", "طعام"))))

    fun placement(id: Int = 1, status: String = "PUBLISHED", application: PlacementApplicationResponse? = null, seat: SeatResponse? = null) =
        PlacementResponse(
            id = id, programmeId = 7, programmeName = "برنامج التشغيل", businessId = 3, businessName = "مخبز النور",
            title = "مساعد مخبز", startDate = "2027-01-03", endDate = "2027-03-31", workingWeekdays = listOf(6, 0, 1, 2, 3),
            startTime = "08:00", endTime = "15:00", dailyWage = 8000, dailyWageDisplay = "80 ILS",
            seatCount = 2, seatsHeld = 0, status = status, statusDisplay = "منشورة", myApplication = application, mySeat = seat,
        )

    fun application(id: Int = 11, status: String = "PENDING") =
        PlacementApplicationResponse(id = id, placementId = 1, workerName = "عامل", status = status, statusDisplay = status)

    fun seat(id: Int = 21, status: String = "ACTIVE", days: List<SeatDayResponse>? = null) =
        SeatResponse(id = id, placementId = 1, placementTitle = "مساعد مخبز", workerName = "عامل", status = status, statusDisplay = status,
            payeeWalletLast4 = "1234", days = days)

    fun day(date: String, assignmentId: String, state: String = "UPCOMING") =
        SeatDayResponse(workDate = date, jobId = "job-$assignmentId", assignmentId = assignmentId, state = state, stateDisplay = state)

    fun periodPay(id: Int = 31, status: String = "DUE", seatId: Int = 21, days: List<PeriodPayDayResponse>? = null, lateMessage: String = "") =
        PeriodPayResponse(id = id, seatId = seatId, placementId = 1, placementTitle = "مساعد مخبز", periodStart = "2027-01-01",
            periodEnd = "2027-01-31", periodDisplay = "يناير ٢٠٢٧", daysCount = 20, totalAmount = 160000, totalAmountDisplay = "1600 ILS",
            dueDate = "2027-02-03", effectiveDueDate = "2027-02-03", status = status, statusDisplay = status, days = days, lateMessage = lateMessage)

    fun payDay(date: String, wageId: String) = PeriodPayDayResponse(workDate = date, wageId = wageId, amount = 8000, amountDisplay = "80 ILS", wageStatus = "AWAITING_ACK")

    fun assignment(id: String, placementSeatId: Int? = null, status: String = "ACCEPTED") = AssignmentResponse(
        id = id, job = "job-$id", jobTitle = "Job $id", workerPhone = "+970599000001", businessName = "Biz",
        jobWorkDate = "2027-01-05", jobStartTime = "08:00:00", jobEndTime = "15:00:00", status = status,
        offeredAt = null, acceptedAt = null, cancelledAt = null, cancellationReason = "", placementSeatId = placementSeatId,
        completionLabel = if (placementSeatId != null) "أتممت يوم عملي" else null,
    )

    fun wage(id: String, assignmentId: String) = WageObligationResponse(
        id = id, assignment = assignmentId, workerPhone = "+970599000001", jobTitle = "Day Work", amount = 8000, currency = "ILS",
        amountDisplay = "80 ILS", dueDate = "2027-02-03", status = "AWAITING_ACK", createdAt = "2027-01-05T08:00:00Z", declarations = emptyList(),
    )
}
