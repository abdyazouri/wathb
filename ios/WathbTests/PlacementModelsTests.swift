import XCTest
@testable import Wathb

/// The server's JSON (backend placements, docs/API.md) parses into the app's models.
final class PlacementModelsTests: XCTestCase {
    func testAPlacementParsesWithItsTermsTheMonthlyEstimateAndTheWorkersOwnApplication() throws {
        let p = try PlacementFixtures.decode(Placement.self, #"""
        {"id":5,"programme_id":7,"programme_name":"برنامج","business_id":3,"business_name":"مخبز النور","title":"مساعد مخبز",
         "description":"","speciality":null,"speciality_display":"","category":"FOOD","location_address":"شارع","location_city":"غزة",
         "start_date":"2027-01-03","end_date":"2027-03-31","working_weekdays":[6,0,1,2,3],"start_time":"08:00:00","end_time":"15:00:00",
         "daily_hours":"7.00","daily_wage":8000,"daily_wage_display":"80 ILS","monthly_estimate":{"amount":173333,"display":"1733 ILS","label":"تقدير شهري"},
         "seat_count":2,"seats_held":1,"status":"PUBLISHED","status_display":"منشورة","pay_period":"MONTH","pay_grace_days":3,
         "kind_display":"فرصة عمل ممتدة","my_application":{"id":11,"placement_id":5,"status":"PENDING","status_display":"قيد الانتظار","cover_note":"","applied_at":"2026-12-30T10:00:00Z","seat_id":null},"my_seat":null}
        """#)
        XCTAssertEqual(p.id, 5)
        XCTAssertEqual(p.weekdays, [6, 0, 1, 2, 3])
        XCTAssertEqual(p.dailyWage, 8000)
        XCTAssertEqual(p.monthlyEstimate?.label, "تقدير شهري")
        XCTAssertEqual(p.myApplication?.status, "PENDING")
        XCTAssertNil(p.mySeat)
        XCTAssertEqual(p.kindDisplay, "فرصة عمل ممتدة")
    }

    func testASeatParsesWithItsCalendarOfDaysAndTheirStates() throws {
        let s = try PlacementFixtures.decode(Seat.self, #"""
        {"id":21,"placement_id":5,"placement_title":"مساعد مخبز","worker_id":"w1","worker_name":"عامل","status":"ACTIVE","status_display":"نشط",
         "offered_at":"2026-12-30T10:00:00Z","accepted_at":"2026-12-31T10:00:00Z","ended_at":null,"end_reason":"",
         "terms_snapshot":{"daily_wage":8000,"start_date":"2027-01-03","end_date":"2027-03-31"},"payee_wallet_last4":"1234","payee_wallet_provider":"JAWWAL_PAY",
         "days_generated":3,"days_absent":1,"days_excused":0,
         "days":[{"work_date":"2027-01-03","job_id":"j1","assignment_id":"a1","assignment_status":"COMPLETED","state":"RECORDED","state_display":"مسجَّل","wage_due_date":"2027-02-03","absence":null},
                 {"work_date":"2027-01-04","job_id":"j2","assignment_id":"a2","assignment_status":"CANCELLED","state":"ABSENT","state_display":"غائب","wage_due_date":null,
                  "absence":{"id":9,"seat_id":21,"work_date":"2027-01-04","excused":false,"excuse_kind":null,"excuse_kind_display":"","excuse_note":""}}]}
        """#)
        XCTAssertEqual(s.status, "ACTIVE")
        XCTAssertTrue(s.isRunning)
        XCTAssertEqual(s.days?.count, 2)
        XCTAssertEqual(s.days?[0].stateDisplay, "مسجَّل")
        XCTAssertEqual(s.days?[1].absence?.id, 9)
        XCTAssertFalse(s.days![1].absence!.isExcused)
        if case .number(let wage)? = s.termsSnapshot?["daily_wage"] { XCTAssertEqual(wage, 8000) } else { XCTFail("daily_wage") }
    }

    func testTheSeatsAbsencesParseWithTheStreakAndTheTerminationRequests() throws {
        let a = try PlacementFixtures.decode(SeatAbsences.self, #"""
        {"seat_id":21,"status":"ACTIVE","absences":[{"id":9,"seat_id":21,"work_date":"2027-01-04","excused":true,"excuse_kind":"SICK","excuse_kind_display":"مرض","excuse_note":"زكام"}],
         "unexcused_streak":["2027-01-06","2027-01-07","2027-01-10"],"absence_threshold_days":3,"may_request_termination":true,"end_reason":"",
         "termination_requests":[{"id":2,"seat_id":21,"status":"PENDING","status_display":"قيد النظر","reason":"","absent_days":["2027-01-06"],"created_at":"2027-01-10T15:00:00Z","decided_at":null,"decision_note":""}]}
        """#)
        XCTAssertEqual(a.mayRequestTermination, true)
        XCTAssertEqual(a.unexcusedStreak?.count, 3)
        XCTAssertEqual(a.absences?.first?.excuseKindDisplay, "مرض")
        XCTAssertEqual(a.terminationRequests?.first?.status, "PENDING")
    }

    func testAPeriodPayParsesWithItsDaysAndExtensionRequestAndItsHelpersFollowTheStatus() throws {
        let pp = try PlacementFixtures.decode(PeriodPay.self, #"""
        {"id":31,"seat_id":21,"placement_id":5,"placement_title":"مساعد مخبز","business_name":"مخبز النور","worker_id":"w1",
         "period_start":"2027-01-01","period_end":"2027-01-31","period_display":"يناير ٢٠٢٧","days_count":20,"total_amount":160000,"total_amount_display":"1600 ILS",
         "due_date":"2027-02-03","effective_due_date":"2027-02-10","status":"DUE","status_display":"مستحق","declared_at":null,"transaction_reference":"",
         "late_since":null,"payee_wallet_last4":"1234","payee_wallet_provider":"JAWWAL_PAY","late_message":"","report_hint":"",
         "days":[{"work_date":"2027-01-03","wage_id":"wg1","amount":8000,"amount_display":"80 ILS","wage_status":"PENDING","wage_status_display":"معلّق","proof_level":"RECORDED","dispute":null}],
         "extension_request":{"id":4,"period_pay_id":31,"reason_kind":"BANK_DELAY","reason_display":"تأخر البنك","technical":false,"note":"","from_due_date":"2027-02-03",
           "requested_until":"2027-02-10","days_requested":7,"status":"APPROVED","status_display":"مقبول","decider":"INSTITUTION","decider_display":"المؤسسة",
           "decided_as":"PROGRAMME_MANAGER","decided_as_display":"مدير البرنامج","decided_at":"2027-02-01T09:00:00Z","decision_note":"","effective_due_date":"2027-02-10","max_extension_days":14}}
        """#)
        XCTAssertEqual(pp.effectiveDueDate, "2027-02-10")
        XCTAssertEqual(pp.days?.first?.wageId, "wg1")
        XCTAssertEqual(pp.extensionRequest?.status, "APPROVED")
        XCTAssertEqual(pp.extensionRequest?.daysRequested, 7)
        XCTAssertTrue(pp.payable)
        XCTAssertFalse(pp.canAskExtension)  // a request already exists
        XCTAssertFalse(pp.awaitsWorker)
        XCTAssertFalse(pp.isLate)
        let late = PlacementFixtures.periodPay(status: "LATE")
        XCTAssertTrue(late.isLate); XCTAssertTrue(late.payable); XCTAssertFalse(late.canAskExtension)  // too late to ask
        let open = PlacementFixtures.periodPay(status: "OPEN")
        XCTAssertFalse(open.canAskExtension); XCTAssertFalse(open.payable)  // a running period: not yet closed, nothing to extend
        XCTAssertTrue(PlacementFixtures.periodPay(status: "DUE").canAskExtension)
        XCTAssertTrue(PlacementFixtures.periodPay(status: "AWAITING_ACK").awaitsWorker)
    }

    func testTheQualificationParsesWithTheTwoConsentsAndTheirTextsAndDocumentsOff() throws {
        let json = #"""
        {"education_level":"DIPLOMA","education_level_display":"دبلوم","speciality":"NURSING","speciality_display":"تمريض","graduation_year":2020,
         "years_experience":3,"syndicate_name":"","syndicate_number":"","reference_name":"","reference_phone":"","documents_enabled":false,"document":null,
         "consents":{"DOCUMENT_UPLOAD":{"given":false,"recorded_at":null,"text_version":1,"text":"نص موافقة رفع المستند"},
                     "CANDIDATE_VISIBILITY":{"given":true,"recorded_at":"2026-12-30T10:00:00Z","text_version":1,"text":"نص موافقة الظهور"}},
         "trust":{"declared":true,"document_checked":[],"proven_by_work_days":12,"labels":{"DECLARED":"مصرَّح به","DOCUMENT_CHECKED":"موثّق بمستند","PROVEN_BY_WORK":"مثبت بالعمل"}},
         "lists":{"education_level":[{"value":"NONE","label":"بلا"},{"value":"DIPLOMA","label":"دبلوم"}],"speciality":[{"value":"NURSING","label":"تمريض"}]}}
        """#
        let q = try PlacementFixtures.decode(Qualification.self, json)
        XCTAssertEqual(q.educationLevel, "DIPLOMA")
        XCTAssertEqual(q.graduationYear, 2020)
        XCTAssertFalse(q.uploadsEnabled)
        XCTAssertEqual(q.consents?.count, 2)
        XCTAssertTrue(q.consents!["CANDIDATE_VISIBILITY"]!.isGiven)
        XCTAssertEqual(q.consents?["DOCUMENT_UPLOAD"]?.text, "نص موافقة رفع المستند")
        XCTAssertEqual(q.trust?.provenByWorkDays, 12)
        XCTAssertEqual(q.options("education_level").count, 2)
        XCTAssertFalse(json.contains("national_id"))  // no national ID anywhere in the shape
    }

    func testAnAssignmentParsesPlacementSeatIdAndCompletionLabelAbsentOnOlderServers() throws {
        let on = PlacementFixtures.assignment("a1", placementSeatId: 21)
        XCTAssertEqual(on.placementSeatId, 21)
        XCTAssertEqual(on.completionLabel, "أتممت يوم عملي")
        let off = PlacementFixtures.assignment("a1")
        XCTAssertNil(off.placementSeatId)
        XCTAssertNil(off.completionLabel)
        XCTAssertFalse(off.isPlacementDay)
    }

    func testThePlacementPeriodErrorReadsAsPlainArabicNeverARawCode() {
        let body = Data(#"{"error":"placement_period","detail":"هذا يوم من فرصة عمل ممتدة: أجره يُدفع عن الفترة كلها."}"#.utf8)
        XCTAssertEqual(PlacementErrors.code(body), "placement_period")
        // The shared parser (used by the day screens) keeps the server's own Arabic sentence.
        XCTAssertEqual(APIClient.message(from: body), "هذا يوم من فرصة عمل ممتدة: أجره يُدفع عن الفترة كلها.")
        XCTAssertFalse(PlacementErrors.periodOnly.contains("placement_period"))
        XCTAssertTrue(PlacementErrors.periodOnly.contains("صفحة المقعد"))
        XCTAssertNil(PlacementErrors.code(Data("not json".utf8)))
    }
}
