import XCTest
@testable import Wathb

/// The screens' pure decisions: what is listed where, and what the worker or host reads.
final class PlacementLogicTests: XCTestCase {
    private typealias F = PlacementFixtures

    func testTasksKeepTheDailyWorkApartFromTheGeneratedPlacementDays() {
        let all = [F.assignment("d1"), F.assignment("p1", placementSeatId: 21), F.assignment("d2"), F.assignment("p2", placementSeatId: 22)]
        let split = PlacementLogic.splitTasks(all)
        XCTAssertEqual(split.daily.map(\.id), ["d1", "d2"])
        XCTAssertEqual(split.placement.map(\.id), ["p1", "p2"])
        // Without placements nothing moves: the list is exactly as today.
        let plain = [F.assignment("d1"), F.assignment("d2")]
        XCTAssertEqual(PlacementLogic.splitTasks(plain).daily, plain)
        XCTAssertTrue(PlacementLogic.splitTasks(plain).placement.isEmpty)
    }

    func testAGeneratedDaysWageIsNeverListedDayByDay() {
        let wages = [F.wage("w1", assignment: "d1"), F.wage("w2", assignment: "p1"), F.wage("w3", assignment: "d2")]
        XCTAssertEqual(PlacementLogic.dailyWages(wages, placementAssignmentIds: ["p1"]).map(\.id), ["w1", "w3"])
        XCTAssertEqual(PlacementLogic.dailyWages(wages, placementAssignmentIds: []), wages)
    }

    func testMyApplicationsShowOnlyThePlacementsAppliedToOrSeatedIn() {
        let mine = PlacementLogic.mine([F.placement(1), F.placement(2, application: F.application()), F.placement(3, seat: F.seat())])
        XCTAssertEqual(mine.map(\.id), [2, 3])
    }

    func testWeekdayNamesReadSaturdayToFridayInArabic() {
        XCTAssertEqual(PlacementLogic.weekdayNames([0, 6, 5]), "السبت، الأحد، الاثنين")
        XCTAssertEqual(PlacementLogic.weekdayNames([]), "")
    }

    func testTheSeatMessageIsClearForAPausedSeatTheServersLateSentenceFirst() {
        let paused = F.seat(status: "PAUSED_UNPAID")
        XCTAssertEqual(PlacementLogic.seatMessage(paused, pays: [F.periodPay(status: "LATE", lateMessage: "تأخر أجر يناير")]), "تأخر أجر يناير")
        XCTAssertTrue(PlacementLogic.seatMessage(paused, pays: [])!.contains("توقف المقعد"))
        XCTAssertTrue(PlacementLogic.seatMessage(F.seat(status: "OFFERED"), pays: [])!.contains("مرة واحدة"))
        XCTAssertNil(PlacementLogic.seatMessage(F.seat(status: "ACTIVE"), pays: []))
        var withdrawn = F.seat(status: "WITHDRAWN"); withdrawn.endReason = "سفر"
        XCTAssertTrue(PlacementLogic.seatMessage(withdrawn, pays: [])!.contains("سفر"))
    }

    func testThePeriodMessageFollowsTheStatusLatePayAndAwaitingConfirmationFirst() {
        XCTAssertEqual(PlacementLogic.periodMessage(F.periodPay(status: "LATE", lateMessage: "تأخر")), "تأخر")
        XCTAssertTrue(PlacementLogic.periodMessage(F.periodPay(status: "LATE"))!.contains("تأخر أجر هذه الفترة"))
        XCTAssertTrue(PlacementLogic.periodMessage(F.periodPay(status: "AWAITING_ACK"))!.contains("مرة واحدة"))
        XCTAssertTrue(PlacementLogic.periodMessage(F.periodPay(status: "DISPUTED"))!.contains("مشرف وَثْب"))
        XCTAssertTrue(PlacementLogic.periodMessage(F.periodPay(status: "VERIFIED"))!.contains("موثّقة"))
        XCTAssertNil(PlacementLogic.periodMessage(F.periodPay(status: "DECLARED")))
    }

    func testTheExtensionRequestsStateReadsForTheWorkerAndTheHost() {
        func req(_ status: String) -> ExtensionRequest {
            ExtensionRequest(id: 4, periodPayId: 31, reasonKind: "BANK_DELAY", fromDueDate: "2027-02-03", requestedUntil: "2027-02-10",
                             status: status, deciderDisplay: "المؤسسة", decidedAsDisplay: "مدير البرنامج")
        }
        func pay(_ status: String) -> PeriodPay { var p = F.periodPay(); p.extensionRequest = req(status); return p }
        XCTAssertNil(PlacementLogic.extensionMessage(F.periodPay()))
        XCTAssertTrue(PlacementLogic.extensionMessage(pay("PENDING"))!.contains("المؤسسة"))
        XCTAssertTrue(PlacementLogic.extensionMessage(pay("APPROVED"))!.contains("مدير البرنامج"))
        XCTAssertTrue(PlacementLogic.extensionMessage(pay("REFUSED"))!.contains(ArabicFormat.date("2027-02-03")))
        XCTAssertTrue(PlacementLogic.extensionMessage(pay("REROUTED"))!.contains("مدير البرنامج"))
    }

    func testTheExtensionDateMustBeAfterTheCurrentDueDateAndWithinTheServersMaximum() {
        XCTAssertEqual(PlacementLogic.extensionDateError(until: "", effectiveDue: "2027-02-03", maxDays: 14), PlacementLogic.untilRequired)
        XCTAssertEqual(PlacementLogic.extensionDateError(until: nil, effectiveDue: "2027-02-03", maxDays: 14), PlacementLogic.untilRequired)
        XCTAssertEqual(PlacementLogic.extensionDateError(until: "2027-02-03", effectiveDue: "2027-02-03", maxDays: 14), PlacementLogic.untilNotAfter)
        XCTAssertEqual(PlacementLogic.extensionDateError(until: "2027-01-20", effectiveDue: "2027-02-03", maxDays: 14), PlacementLogic.untilNotAfter)
        XCTAssertNil(PlacementLogic.extensionDateError(until: "2027-02-17", effectiveDue: "2027-02-03", maxDays: 14))  // exactly the maximum
        XCTAssertEqual(PlacementLogic.extensionDateError(until: "2027-02-18", effectiveDue: "2027-02-03", maxDays: 14), PlacementLogic.tooLong(14))
        XCTAssertEqual(PlacementLogic.extensionDateError(until: "2027-02-11", effectiveDue: "2027-02-03", maxDays: 7), PlacementLogic.tooLong(7))
        XCTAssertNil(PlacementLogic.extensionDateError(until: "2027-02-10", effectiveDue: "2027-02-03T00:00:00", maxDays: 14))
    }

    func testThePlacementFormIsCheckedBeforeTheServer() {
        func err(title: String = "مساعد", start: String = "2027-01-03", end: String = "2027-03-31", days: [Int] = [0, 1],
                 from: String = "08:00", to: String = "15:00", wage: Int? = 80, seats: Int? = 1) -> String? {
            PlacementLogic.placementFormError(title: title, startDate: start, endDate: end, weekdays: days, startTime: from, endTime: to, wageIls: wage, seats: seats)
        }
        XCTAssertNil(err())
        XCTAssertEqual(err(title: " "), "اكتب عنوان فرصة العمل الممتدة.")
        XCTAssertEqual(err(end: ""), "اختر تاريخي البداية والنهاية.")
        XCTAssertTrue(err(end: "2027-01-02")!.contains("تاريخ النهاية"))
        XCTAssertTrue(err(days: [])!.contains("يوم عمل"))
        XCTAssertTrue(err(to: "08:00")!.contains("وقت الانتهاء"))
        XCTAssertTrue(err(wage: 0)!.contains("الأجر اليومي"))
        XCTAssertTrue(err(seats: 0)!.contains("المقاعد"))
        XCTAssertTrue(err(seats: 201)!.contains("المقاعد"))
    }

    func testTheAdminsMarksMapAGeneratedDaysWageToItsPeriod() {
        let details = [
            F.periodPay(31, status: "DISPUTED", days: [F.payDay("2027-01-03", "wg31-a"), F.payDay("2027-01-04", "wg31-b")]),
            F.periodPay(32, status: "OPEN", days: [F.payDay("2027-01-05", "wg32-a")]),  // an OPEN period has nothing to mark
            F.periodPay(33, status: "AWAITING_ACK", days: [F.payDay("2027-01-06", "wg33-a")]),
        ]
        let marks = PlacementLogic.marks(details)
        XCTAssertEqual(marks["wg31-a"]?.id, 31)
        XCTAssertEqual(marks["wg31-b"]?.id, 31)
        XCTAssertEqual(marks["wg33-a"]?.id, 33)
        XCTAssertNil(marks["wg32-a"])
        XCTAssertNil(marks["other"])
    }
}
