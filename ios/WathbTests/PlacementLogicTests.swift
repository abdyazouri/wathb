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
        XCTAssertTrue(PlacementLogic.periodMessage(F.periodPay(status: "DECLARED"))!.contains("أعلنت الجهة المستضيفة"))  // every status has its sentence
        XCTAssertNil(PlacementLogic.periodMessage(F.periodPay(status: "SOMETHING_NEW")))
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
        // «قررته المؤسسة», «قرره مشرف وَثْب»: the agreement follows who decided
        var byInstitution = pay("APPROVED"); byInstitution.extensionRequest!.decidedAs = "INSTITUTION"
        XCTAssertTrue(PlacementLogic.extensionMessage(byInstitution)!.contains("(قررته المؤسسة)"))
        var byWathb = pay("APPROVED"); byWathb.extensionRequest!.decidedAs = "WATHB"
        XCTAssertTrue(PlacementLogic.extensionMessage(byWathb)!.contains("(قرره مشرف وَثْب)"))
        XCTAssertEqual(PlacementLogic.decidedBy(nil, display: nil), "")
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

    // MARK: the hand run on an iPhone (1 January): what each reader sees

    private func pay(_ status: String, since: String? = nil, reference: String? = nil, lateMessage: String = "", hint: String? = nil) -> PeriodPay {
        var p = F.periodPay(status: status, lateMessage: lateMessage)
        p.lateSince = since; p.transactionReference = reference; p.reportHint = hint
        return p
    }

    func testEveryPeriodStatusReadsDifferentlyForTheWorkerTheHostAndTheAdmin() {
        for status in ["OPEN", "DUE", "DECLARED", "AWAITING_ACK", "VERIFIED", "DISPUTED", "LATE"] {
            let p = pay(status, since: "2027-02-04", reference: "TEST-1001")
            let worker = PlacementLogic.periodMessage(p, viewer: .worker)
            let host = PlacementLogic.periodMessage(p, viewer: .host)
            let admin = PlacementLogic.periodMessage(p, viewer: .admin)
            XCTAssertEqual([worker, host, admin].compactMap { $0 }.count, 3, "every role has a sentence for \(status)")
            XCTAssertEqual(Set([worker, host, admin].compactMap { $0 }).count, 3, "three different sentences for \(status)")
        }
        // the host's late card: since when, the pause, what to record, the missed days
        let late = PlacementLogic.periodMessage(pay("LATE", since: "2027-02-04", lateMessage: "يصلك إشعار لتأكيد الاستلام"), viewer: .host)!
        for word in ["منذ ٤ فبراير ٢٠٢٧", "المقعد متوقف", "سجّل الدفع", "لا تُحتسب"] { XCTAssertTrue(late.contains(word), word) }
        XCTAssertFalse(late.contains("يصلك إشعار"))  // never the worker's sentence
        XCTAssertFalse(late.contains("أبلغ عن مشكلة"))
        // the host's declared card: recorded, with the reference kept left to right, waiting for one confirmation
        let declared = PlacementLogic.periodMessage(pay("AWAITING_ACK", reference: "TEST-1001", hint: "إن وصلك المبلغ كاملًا أكّده"), viewer: .host)!
        XCTAssertTrue(declared.contains("سُجِّل الدفع برقم العملية \u{2066}TEST-1001\u{2069}"))
        XCTAssertTrue(declared.contains("بانتظار تأكيد العامل"))
        XCTAssertFalse(declared.contains("إن وصلك المبلغ"))
        // the worker keeps the server's sentences; the due date stands once on the card (its meta line), never in the sentence too
        XCTAssertEqual(PlacementLogic.periodMessage(pay("AWAITING_ACK", hint: "إن وصلك المبلغ كاملًا أكّده"), viewer: .worker), "إن وصلك المبلغ كاملًا أكّده")
        for viewer in [PeriodViewer.worker, .host, .admin] {
            XCTAssertFalse(PlacementLogic.periodMessage(pay("DUE"), viewer: viewer)!.contains("٣ فبراير ٢٠٢٧"), "\(viewer) DUE")
            XCTAssertFalse(PlacementLogic.periodMessage(pay("LATE", since: "2027-02-04"), viewer: viewer)!.contains("٣ فبراير ٢٠٢٧"), "\(viewer) LATE")
        }
        XCTAssertTrue(PlacementLogic.periodMessage(pay("DUE"), viewer: .host)!.contains("سجّل رقم العملية قبل الموعد"))
    }

    func testAPlacementDaysHeadingIsTheSeatCalendarsStateAndItsWordsNeverTheDailyOnes() {
        XCTAssertEqual(PlacementLogic.dayHeading(attended: false, completionStatus: nil), "قادم")
        XCTAssertEqual(PlacementLogic.dayHeading(attended: true, completionStatus: nil), "حضر")
        XCTAssertEqual(PlacementLogic.dayHeading(attended: true, completionStatus: "SUBMITTED"), "أتمّ")
        XCTAssertEqual(PlacementLogic.dayHeading(attended: true, completionStatus: "CONFIRMED"), "مسجَّل")
        let dailyWords = [["صاحب", "العمل"].joined(separator: " "), "المهمة", "\u{2014}", "أجرك"]  // the daily screen's words and its dash
        for w in PlacementLogic.DayWords.all { for d in dailyWords { XCTAssertFalse(w.contains(d), "\(w) holds \(d)") } }
        XCTAssertTrue(PlacementLogic.DayWords.request.contains("يُدفع أجره مع الفترة"))
        XCTAssertTrue(PlacementLogic.DayWords.hostCard.contains("ويطلب تأكيده"))
        XCTAssertEqual(PlacementLogic.DayWords.upcomingLine(date: "٢ يناير ٢٠٢٧", time: "٨:٠٠ صباحًا"), "يبدأ ٢ يناير ٢٠٢٧ الساعة ٨:٠٠ صباحًا")
        XCTAssertTrue(PlacementLogic.DayWords.noCancelWorker.contains("«الانسحاب من المقعد»"))
        XCTAssertTrue(PlacementLogic.DayWords.noCancelHost.contains("«طلب إنهاء المقعد»"))
    }

    func testTheHostsCardOfAPlacementDayOffersAButtonOnlyWhereTheSeatCalendarsStateAllowsIt() {
        func act(_ state: String?, _ completion: String?, _ byWorker: Bool?, _ workDay: Bool, _ status: String = "ACCEPTED") -> PlacementLogic.HostDayAction {
            PlacementLogic.hostDayAction(state: state, completionStatus: completion, requestedByWorker: byWorker, isWorkDay: workDay, assignmentStatus: status)
        }
        XCTAssertEqual(act("UPCOMING", nil, nil, false), .none)           // before the work date
        XCTAssertEqual(act("UPCOMING", nil, nil, true), .record)          // the work day: a request the worker confirms
        XCTAssertEqual(act("ATTENDED", nil, nil, true), .record)
        XCTAssertEqual(act("ATTENDED", nil, nil, false), .none)           // after the day: the cycle, not the host
        XCTAssertEqual(act("DONE", "SUBMITTED", true, true, "ACTIVE"), .confirm)
        XCTAssertEqual(act("DONE", "SUBMITTED", false, true, "ACTIVE"), .waitingWorker)
        XCTAssertEqual(act("RECORDED", "CONFIRMED", true, false, "COMPLETED"), .recorded)
        XCTAssertEqual(act("VERIFIED", "CONFIRMED", false, false, "COMPLETED"), .recorded)
        XCTAssertEqual(act("ABSENT", nil, nil, true), .absent)
        XCTAssertEqual(act("EXCUSED", nil, nil, false), .excused)
        XCTAssertEqual(act("ATTENDED", "DISPUTED", true, true, "ACTIVE"), .disputed)
        XCTAssertEqual(act("UPCOMING", nil, nil, true, "CANCELLED"), .none)
        XCTAssertTrue(PlacementLogic.dayClosed("ABSENT")); XCTAssertTrue(PlacementLogic.dayClosed("EXCUSED")); XCTAssertFalse(PlacementLogic.dayClosed("DONE"))
        XCTAssertTrue(PlacementLogic.DayWords.hostAbsent.contains("أن يضيف عذرًا"))
    }

    func testTheProgrammesNameIsNeverPrefixedTwice() {
        XCTAssertEqual(PlacementLogic.programmeLine("برنامج التشغيل الممتد (مثال)"), "برنامج التشغيل الممتد (مثال)")
        XCTAssertEqual(PlacementLogic.programmeLine("الشتاء"), "برنامج الشتاء")
        XCTAssertEqual(PlacementLogic.programmeLine(" برنامج الشتاء "), "برنامج الشتاء")
    }

    func testAnApplicantWhoWasOfferedASeatIsListedUnderTheSeats() {
        let apps = [F.application(1, status: "PENDING"), F.application(2, status: "OFFERED"), F.application(3, status: "REJECTED"), F.application(4, status: "WITHDRAWN")]
        XCTAssertEqual(PlacementLogic.applicantsShown(apps).map(\.id), [1, 3, 4])
        XCTAssertEqual(PlacementLogic.applicantsUnderSeats(apps), 1)
        XCTAssertEqual(PlacementLogic.applicantsUnderSeats([]), 0)
    }

    func testASeatWithNoDayYetNamesItsFirstWorkingDay() throws {
        let seat = try F.decode(Seat.self, #"""
        {"id":21,"placement_id":1,"placement_title":"مساعد مخبز","status":"ACTIVE","terms_snapshot":{"start_date":"2027-01-01","end_date":"2027-03-31",
         "working_weekdays":[6,0,1,2,3],"start_time":"08:00:00","end_time":"14:00:00","daily_wage":8000,"pay_period":"MONTH","pay_grace_days":3}}
        """#)
        // accepted on Friday 1 January: the first day is Sunday 3 January
        XCTAssertEqual(PlacementLogic.firstDayLine(seat, today: PlacementLogic.isoDay("2027-01-01")!), "أول يوم عمل: الأحد ٣ يناير. تظهر أيامك هنا يومًا بيوم.")
        XCTAssertEqual(PlacementLogic.firstWorkingDay(start: "2027-01-01", end: "2027-03-31", weekdays: [6, 0, 1, 2, 3], today: PlacementLogic.isoDay("2026-12-20")!),
                       PlacementLogic.isoDay("2027-01-03"))
        XCTAssertEqual(PlacementLogic.firstWorkingDay(start: "2026-12-01", end: "2027-03-31", weekdays: Array(0...6), today: PlacementLogic.isoDay("2027-01-01")!),
                       PlacementLogic.isoDay("2027-01-01"))
        XCTAssertNil(PlacementLogic.firstWorkingDay(start: "2026-12-01", end: "2026-12-31", weekdays: Array(0...6), today: PlacementLogic.isoDay("2027-01-01")!))
        XCTAssertEqual(PlacementLogic.seatWeekdays(seat), [6, 0, 1, 2, 3])
        XCTAssertEqual(PlacementLogic.seatGraceDays(seat), 3)
        XCTAssertEqual(PlacementLogic.seatTerm(seat, "start_time"), "08:00:00")
        XCTAssertTrue(PlacementLogic.firstDayLine(F.seat(status: "ACTIVE"), today: PlacementLogic.isoDay("2027-01-01")!).contains("تاريخ البداية"))  // no terms
    }

    func testTheConsentDialogHasOneTitleAndFlowingParagraphs() {
        let text = "رفع مستند المؤهل\n\nالمستند الذي ترفعه يُحفظ في تطبيق وَثْب، ولا يراه إلا:\n١. أعضاء المؤسسة.\n٢. فريق وَثْب.\n\nلا يراه أبدًا: المنشآت،\nولا المانحون."
        let parts = PlacementLogic.consentParts(title: "رفع مستند المؤهل", text: text)
        XCTAssertEqual(parts.title, "رفع مستند المؤهل")
        XCTAssertEqual(parts.body, "المستند الذي ترفعه يُحفظ في تطبيق وَثْب، ولا يراه إلا: ١. أعضاء المؤسسة. ٢. فريق وَثْب.\n\nلا يراه أبدًا: المنشآت، ولا المانحون.")
        XCTAssertFalse(parts.body.hasPrefix("رفع مستند"))
        XCTAssertEqual(PlacementLogic.consentParts(title: "الظهور للمؤسسات كمرشَّح", text: "نص بلا عنوان").body, "نص بلا عنوان")
    }

    func testTheAdminsListShowsOneRowPerDisputedPeriodAndOnePerOrdinaryDay() {
        let period = F.periodPay(31, status: "DISPUTED")
        let items = [("w1", "day"), ("w2", "period"), ("w3", "period"), ("w4", "day"), ("w5", "period")]
        let rows = PlacementLogic.groupByPeriod(items, wageId: { $0.0 }, pay: { id in items.first { $0.0 == id }?.1 == "period" ? period : nil })
        XCTAssertEqual(rows.count, 3)
        guard case .single(let first) = rows[0], case .period(let pay, let grouped) = rows[1], case .single(let last) = rows[2] else { return XCTFail("rows") }
        XCTAssertEqual(first.0, "w1")
        XCTAssertEqual(pay.id, 31)
        XCTAssertEqual(grouped.map(\.0), ["w2", "w3", "w5"])
        XCTAssertEqual(last.0, "w4")
        XCTAssertTrue(PlacementLogic.groupByPeriod([String](), wageId: { $0 }, pay: { _ in nil }).isEmpty)
    }
}
