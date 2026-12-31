import Foundation
@testable import Wathb

/// Shared fixtures of «فرص العمل الممتدة» for the tests (the server's shapes, docs/PLACEMENTS.md).
enum PlacementFixtures {
    static let decoder: JSONDecoder = { let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d }()

    static func decode<T: Decodable>(_ type: T.Type, _ json: String) throws -> T {
        try TolerantDecoding.decode(type, from: Data(json.utf8), using: decoder).0
    }

    /// GET app/rules/ on a server where placements are on: the `placements` object exists.
    static var rulesOn: AppRulesPayload {
        try! decoder.decode(AppRulesPayload.self, from: Data(#"""
        {"version":4,"labels":{},"lists":{"category":[{"value":"FOOD","label":"طعام"}]},"texts":{},
         "placements":{"lists":{"excuse_kind":[{"value":"SICK","label":"مرض"},{"value":"OTHER","label":"أخرى"}],
           "extension_reason":[{"value":"BANK_DELAY","label":"تأخر البنك","technical":false},{"value":"TECHNICAL","label":"عطل تقني","technical":true}],
           "pay_period":[{"value":"MONTH","label":"شهر"}]},
           "defaults":{"pay_period":"MONTH","pay_grace_days":3,"max_extension_days":14},"texts":{"consent":"نص"}}}
        """#.utf8))
    }

    /// The same server with PLACEMENTS_ENABLED off: no `placements` key at all.
    static var rulesOff: AppRulesPayload {
        try! decoder.decode(AppRulesPayload.self, from: Data(#"{"version":3,"labels":{},"lists":{"category":[{"value":"FOOD","label":"طعام"}]},"texts":{}}"#.utf8))
    }

    static func placement(_ id: Int = 1, status: String = "PUBLISHED", application: PlacementApplication? = nil, seat: Seat? = nil) -> Placement {
        Placement(id: id, programmeId: 7, programmeName: "برنامج التشغيل", businessId: 3, businessName: "مخبز النور", title: "مساعد مخبز",
                  startDate: "2027-01-03", endDate: "2027-03-31", workingWeekdays: [6, 0, 1, 2, 3], startTime: "08:00", endTime: "15:00",
                  dailyWage: 8000, dailyWageDisplay: "80 ILS", seatCount: 2, seatsHeld: 0, status: status, statusDisplay: "منشورة",
                  myApplication: application, mySeat: seat)
    }

    static func application(_ id: Int = 11, status: String = "PENDING") -> PlacementApplication {
        PlacementApplication(id: id, placementId: 1, workerName: "عامل", status: status, statusDisplay: status)
    }

    static func seat(_ id: Int = 21, status: String = "ACTIVE", days: [SeatDay]? = nil) -> Seat {
        Seat(id: id, placementId: 1, placementTitle: "مساعد مخبز", workerName: "عامل", status: status, statusDisplay: status, payeeWalletLast4: "1234", days: days)
    }

    static func day(_ date: String, _ assignmentId: String, _ state: String = "UPCOMING") -> SeatDay {
        SeatDay(workDate: date, jobId: "job-\(assignmentId)", assignmentId: assignmentId, state: state, stateDisplay: state)
    }

    static func periodPay(_ id: Int = 31, status: String = "DUE", seatId: Int = 21, days: [PeriodPayDay]? = nil, lateMessage: String = "",
                          effectiveDue: String = "2027-02-03") -> PeriodPay {
        PeriodPay(id: id, seatId: seatId, placementId: 1, placementTitle: "مساعد مخبز", periodStart: "2027-01-01", periodEnd: "2027-01-31",
                  periodDisplay: "يناير ٢٠٢٧", daysCount: 20, totalAmount: 160000, totalAmountDisplay: "1600 ILS", dueDate: "2027-02-03",
                  effectiveDueDate: effectiveDue, status: status, statusDisplay: status, lateMessage: lateMessage, days: days)
    }

    static func payDay(_ date: String, _ wageId: String) -> PeriodPayDay {
        PeriodPayDay(workDate: date, wageId: wageId, amount: 8000, amountDisplay: "80 ILS", wageStatus: "AWAITING_ACK")
    }

    static func assignment(_ id: String, placementSeatId: Int? = nil, status: String = "ACCEPTED") -> Assignment {
        try! decode(Assignment.self, """
        {"id":"\(id)","job":"job-\(id)","job_title":"Job \(id)","worker_phone":"+970599000001","business_name":"Biz","status":"\(status)",
         "job_work_date":"2027-01-05","job_start_time":"08:00:00","job_end_time":"15:00:00"\(placementSeatId.map { ",\"placement_seat_id\":\($0),\"completion_label\":\"أتممت يوم عملي\"" } ?? "")}
        """)
    }

    static func wage(_ id: String, assignment: String) -> WageObligation {
        try! decode(WageObligation.self, """
        {"id":"\(id)","assignment":"\(assignment)","job_title":"Day Work","worker_phone":"+970599000001","amount":8000,"currency":"ILS",
         "amount_display":"80 ILS","due_date":"2027-02-03","status":"AWAITING_ACK","declarations":[]}
        """)
    }
}

/// Every call fails unless a test sets it: a model never reaches an endpoint it should not (android: the stub repository).
final class FakePlacementsClient: PlacementsClient, @unchecked Sendable {
    struct Unset: Error {}
    var calls: [String] = []
    var placementsList: [Placement] = []
    var seatsList: [Seat] = []
    var seatById: [Int: Seat] = [:]
    var absencesById: [Int: SeatAbsences] = [:]
    var periodPayList: [PeriodPay] = []
    var periodPayById: [Int: PeriodPay] = [:]
    var applicationsById: [Int: [PlacementApplication]] = [:]
    var placementById: [Int: Placement] = [:]
    var qualificationValue: Qualification?
    var onApply: ((Int, String) throws -> PlacementApplication)?
    var onOffer: ((Int, Int) throws -> PlacementApplication)?
    var onConfirm: ((Int, String?) throws -> PeriodPay)?
    var onReport: ((Int, String, String) throws -> PeriodPay)?
    var onSettle: ((Int, String, String) throws -> PeriodPay)?
    var onConsent: ((String, Bool) throws -> Qualification)?

    private func note(_ s: String) { calls.append(s) }

    func placements() async throws -> [Placement] { note("placements"); return placementsList }
    func placement(_ id: Int) async throws -> Placement { note("placement:\(id)"); guard let p = placementById[id] else { throw Unset() }; return p }
    func createPlacement(_ r: PlacementCreateRequest) async throws -> Placement { throw Unset() }
    func publishPlacement(_ id: Int) async throws -> Placement { throw Unset() }
    func cancelPlacement(_ id: Int, reason: String) async throws -> Placement { throw Unset() }
    func apply(_ id: Int, coverNote: String) async throws -> PlacementApplication { note("apply:\(id):\(coverNote)"); guard let f = onApply else { throw Unset() }; return try f(id, coverNote) }
    func applications(_ id: Int) async throws -> [PlacementApplication] { note("applications:\(id)"); return applicationsById[id] ?? [] }
    func offer(placement: Int, application: Int) async throws -> PlacementApplication { note("offer:\(placement):\(application)"); guard let f = onOffer else { throw Unset() }; return try f(placement, application) }
    func reject(placement: Int, application: Int) async throws -> PlacementApplication { throw Unset() }
    func withdrawApplication(placement: Int, application: Int) async throws -> PlacementApplication { throw Unset() }
    func placementSeats(_ id: Int) async throws -> [Seat] { note("placementSeats:\(id)"); return seatsList }
    func seats() async throws -> [Seat] { note("seats"); return seatsList }
    func seat(_ id: Int) async throws -> Seat { note("seat:\(id)"); guard let s = seatById[id] else { throw APIError(message: "المقعد غير موجود.", status: 404) }; return s }
    func acceptSeat(_ id: Int) async throws -> Seat { throw Unset() }
    func declineSeat(_ id: Int) async throws -> Seat { throw Unset() }
    func withdrawSeat(_ id: Int, reason: String) async throws -> Seat { throw Unset() }
    func seatAbsences(_ id: Int) async throws -> SeatAbsences { note("absences:\(id)"); guard let a = absencesById[id] else { throw Unset() }; return a }
    func excuse(_ absenceId: Int, kind: String, note: String) async throws -> Absence { throw Unset() }
    func requestTermination(seat: Int, reason: String) async throws -> TerminationRequest { throw Unset() }
    func periodPays(seat: Int?) async throws -> [PeriodPay] { note("periodPays:\(seat.map(String.init) ?? "-")"); return periodPayList }
    func periodPay(_ id: Int) async throws -> PeriodPay { note("periodPay:\(id)"); guard let p = periodPayById[id] else { throw Unset() }; return p }
    func declarePeriod(_ id: Int, reference: String) async throws -> PeriodPay { throw Unset() }
    func confirmPeriod(_ id: Int, password: String?) async throws -> PeriodPay { note("confirm:\(id):\(password ?? "-")"); guard let f = onConfirm else { throw Unset() }; return try f(id, password) }
    func reportPeriod(_ id: Int, category: String, description: String) async throws -> PeriodPay { note("report:\(id)"); guard let f = onReport else { throw Unset() }; return try f(id, category, description) }
    func settlePeriod(_ id: Int, action: String, notes: String) async throws -> PeriodPay { note("settle:\(id):\(action):\(notes)"); guard let f = onSettle else { throw Unset() }; return try f(id, action, notes) }
    func requestExtension(_ id: Int, reasonKind: String, until: String, note: String) async throws -> ExtensionRequest { throw Unset() }
    func qualification() async throws -> Qualification { note("qualification"); guard let q = qualificationValue else { throw Unset() }; return q }
    func updateQualification(_ r: QualificationUpdateRequest) async throws -> Qualification { throw Unset() }
    func consent(kind: String, given: Bool) async throws -> Qualification { note("consent:\(kind):\(given)"); guard let f = onConsent else { throw Unset() }; return try f(kind, given) }
}
