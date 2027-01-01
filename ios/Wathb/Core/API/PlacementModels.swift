import Foundation

/// «فرص العمل الممتدة» (placements, docs/PLACEMENTS.md): the JSON of backend placements/placing.py, periods.py,
/// absence.py, ending.py, extensions.py and api.py. Same shapes as android PlacementModels.kt. Amounts are agorot with
/// the server's Arabic display next to them. Everything here exists only while the server's rules carry `placements`.

/// A value of the rules' `defaults`: pay_period is a string, the day counts are numbers.
enum RuleScalar: Codable, Equatable {
    case int(Int), string(String), other

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if let v = try? c.decode(Int.self) { self = .int(v) }
        else if let v = try? c.decode(Double.self) { self = .int(Int(v)) }
        else if let v = try? c.decode(String.self) { self = .string(v) }
        else { self = .other }
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .int(let v): try c.encode(v)
        case .string(let v): try c.encode(v)
        case .other: try c.encodeNil()
        }
    }

    var int: Int? { if case .int(let v) = self { return v }; return nil }
    var string: String? { if case .string(let v) = self { return v }; return nil }
}

/// The `placements` object of GET app/rules/ (exists only while PLACEMENTS_ENABLED).
struct PlacementsRules: Codable, Equatable {
    var lists: [String: [AppRulesPayload.Option]]? = nil
    var defaults: [String: RuleScalar]? = nil
    var texts: [String: String]? = nil

    func options(_ kind: String) -> [(String, String)] { (lists?[kind] ?? []).map { ($0.value, $0.label) } }
    func label(_ kind: String, _ value: String?) -> String {
        lists?[kind]?.first { $0.value == value }?.label ?? (value ?? "")
    }
    func text(_ key: String, _ builtIn: String) -> String {
        guard let t = texts?[key], !t.isEmpty else { return builtIn }
        return t
    }
    func defaultInt(_ key: String) -> Int? { defaults?[key]?.int }
    func defaultText(_ key: String) -> String? { defaults?[key]?.string }
    /// Longest extension in one request, from the server (14 when it does not say).
    var maxExtensionDays: Int { defaultInt("max_extension_days") ?? 14 }
}

struct MonthlyEstimate: Decodable, Hashable { let amount: Int; let display: String; let label: String }

struct Placement: Decodable, Identifiable, Hashable {
    let id: Int
    let programmeId: Int
    var programmeName: String? = nil
    let businessId: Int
    var businessName: String? = nil
    let title: String
    var description: String? = nil
    var speciality: String? = nil
    var specialityDisplay: String? = nil
    var category: String? = nil
    var locationAddress: String? = nil
    var locationCity: String? = nil
    let startDate: String
    let endDate: String
    var workingWeekdays: [Int]? = nil
    let startTime: String
    let endTime: String
    var dailyHours: String? = nil
    let dailyWage: Int
    var dailyWageDisplay: String? = nil
    var monthlyEstimate: MonthlyEstimate? = nil
    var seatCount: Int? = nil
    var seatsHeld: Int? = nil
    let status: String
    var statusDisplay: String? = nil
    var payPeriod: String? = nil
    var payGraceDays: Int? = nil
    var kindDisplay: String? = nil
    /// The worker's own, when the viewer is a worker.
    var myApplication: PlacementApplication? = nil
    var mySeat: Seat? = nil

    var weekdays: [Int] { workingWeekdays ?? [] }
    var wageDisplay: String { dailyWageDisplay ?? "" }
}

struct PlacementApplication: Decodable, Identifiable, Hashable {
    let id: Int
    let placementId: Int
    var workerId: String? = nil
    var workerName: String? = nil
    let status: String
    var statusDisplay: String? = nil
    var coverNote: String? = nil
    var appliedAt: String? = nil
    var seatId: Int? = nil
}

struct Absence: Decodable, Identifiable, Hashable {
    let id: Int
    let seatId: Int
    let workDate: String
    var excused: Bool? = nil
    var excuseKind: String? = nil
    var excuseKindDisplay: String? = nil
    var excuseNote: String? = nil
    var isExcused: Bool { excused ?? false }
}

/// One generated day of a seat (placements/seats/{id}/days/).
struct SeatDay: Decodable, Identifiable, Hashable {
    let workDate: String
    let jobId: String
    let assignmentId: String
    var assignmentStatus: String? = nil
    /// UPCOMING, ATTENDED, DONE, RECORDED, VERIFIED, ABSENT, EXCUSED
    let state: String
    var stateDisplay: String? = nil
    var wageDueDate: String? = nil
    var absence: Absence? = nil
    var id: String { workDate }
}

struct Seat: Decodable, Identifiable, Hashable {
    let id: Int
    let placementId: Int
    var placementTitle: String? = nil
    var workerId: String? = nil
    var workerName: String? = nil
    /// OFFERED, ACCEPTED, ACTIVE, PAUSED_UNPAID, WITHDRAWN, TERMINATED, COMPLETED
    let status: String
    var statusDisplay: String? = nil
    var offeredAt: String? = nil
    var acceptedAt: String? = nil
    var endedAt: String? = nil
    var endReason: String? = nil
    var termsSnapshot: [String: JSONValue]? = nil
    var payeeWalletLast4: String? = nil
    var payeeWalletProvider: String? = nil
    var daysGenerated: Int? = nil
    var daysAbsent: Int? = nil
    var daysExcused: Int? = nil
    var days: [SeatDay]? = nil

    var title: String { placementTitle ?? "" }
    var isRunning: Bool { ["ACCEPTED", "ACTIVE", "PAUSED_UNPAID"].contains(status) }
}

struct TerminationRequest: Decodable, Identifiable, Hashable {
    let id: Int
    let seatId: Int
    let status: String
    var statusDisplay: String? = nil
    var reason: String? = nil
    var absentDays: [String]? = nil
    var createdAt: String? = nil
    var decidedAt: String? = nil
    var decisionNote: String? = nil
}

struct SeatAbsences: Decodable, Hashable {
    let seatId: Int
    let status: String
    var absences: [Absence]? = nil
    var unexcusedStreak: [String]? = nil
    var absenceThresholdDays: Int? = nil
    var mayRequestTermination: Bool? = nil
    var endReason: String? = nil
    var terminationRequests: [TerminationRequest]? = nil
}

struct DisputeSummary: Decodable, Hashable {
    let id: String
    let category: String
    var categoryDisplay: String? = nil
    let status: String
    var statusDisplay: String? = nil
    var outcome: String? = nil
}

struct PeriodPayDay: Decodable, Identifiable, Hashable {
    let workDate: String
    var wageId: String? = nil
    let amount: Int
    var amountDisplay: String? = nil
    var wageStatus: String? = nil
    var wageStatusDisplay: String? = nil
    var proofLevel: String? = nil
    var dispute: DisputeSummary? = nil
    var id: String { workDate }
}

struct ExtensionRequest: Decodable, Identifiable, Hashable {
    let id: Int
    let periodPayId: Int
    let reasonKind: String
    var reasonDisplay: String? = nil
    var technical: Bool? = nil
    var note: String? = nil
    let fromDueDate: String
    let requestedUntil: String
    var daysRequested: Int? = nil
    /// PENDING, APPROVED, REFUSED, REROUTED
    let status: String
    var statusDisplay: String? = nil
    var deciderDisplay: String? = nil
    /// WATHB or INSTITUTION once decided.
    var decidedAs: String? = nil
    var decidedAsDisplay: String? = nil
    var decidedAt: String? = nil
    var decisionNote: String? = nil
    var effectiveDueDate: String? = nil
    var maxExtensionDays: Int? = nil
}

struct PeriodPay: Decodable, Identifiable, Hashable {
    let id: Int
    let seatId: Int
    let placementId: Int
    var placementTitle: String? = nil
    var businessName: String? = nil
    var workerId: String? = nil
    let periodStart: String
    let periodEnd: String
    var periodDisplay: String? = nil
    var daysCount: Int? = nil
    let totalAmount: Int
    var totalAmountDisplay: String? = nil
    let dueDate: String
    let effectiveDueDate: String
    /// OPEN, DUE, DECLARED, AWAITING_ACK, VERIFIED, DISPUTED, LATE
    let status: String
    var statusDisplay: String? = nil
    var declaredAt: String? = nil
    var transactionReference: String? = nil
    var lateSince: String? = nil
    var payeeWalletLast4: String? = nil
    var payeeWalletProvider: String? = nil
    /// The server's plain sentence while the pay is late; "" otherwise.
    var lateMessage: String? = nil
    var reportHint: String? = nil
    var days: [PeriodPayDay]? = nil
    var extensionRequest: ExtensionRequest? = nil

    var isLate: Bool { status == "LATE" }
    var awaitsWorker: Bool { status == "AWAITING_ACK" }
    /// The host may record the transfer (and ask for an extension while not yet declared).
    var payable: Bool { status == "DUE" || status == "LATE" }
    /// Only a closed period that is due and unpaid (the server refuses a running one with «لا يُطلب التمديد قبل إغلاق الفترة»).
    var canAskExtension: Bool { status == "DUE" && extensionRequest == nil }
    var period: String { periodDisplay ?? "\(periodStart) – \(periodEnd)" }
    var amountDisplay: String { totalAmountDisplay ?? "" }
    var title: String { placementTitle ?? "" }
}

// MARK: - the worker's qualification (section 7)

struct ConsentState: Decodable, Hashable {
    var given: Bool? = nil
    var recordedAt: String? = nil
    var textVersion: Int? = nil
    var text: String? = nil
    var isGiven: Bool { given ?? false }
}

struct Trust: Decodable, Hashable {
    var declared: Bool? = nil
    var documentChecked: [[String: JSONValue]]? = nil
    var provenByWorkDays: Int? = nil
    var labels: [String: String]? = nil
}

struct Qualification: Decodable, Hashable {
    var educationLevel: String? = nil
    var educationLevelDisplay: String? = nil
    var speciality: String? = nil
    var specialityDisplay: String? = nil
    var graduationYear: Int? = nil
    var yearsExperience: Int? = nil
    var syndicateName: String? = nil
    var syndicateNumber: String? = nil
    var referenceName: String? = nil
    var referencePhone: String? = nil
    /// False while QUALIFICATION_DOCUMENTS_ENABLED is off: no upload is shown.
    var documentsEnabled: Bool? = nil
    var consents: [String: ConsentState]? = nil
    var trust: Trust? = nil
    var lists: [String: [AppRulesPayload.Option]]? = nil

    var uploadsEnabled: Bool { documentsEnabled ?? false }
    func options(_ kind: String) -> [(String, String)] { (lists?[kind] ?? []).map { ($0.value, $0.label) } }
}

// MARK: - requests

struct PlacementCreateRequest: Encodable {
    let title: String
    var description = ""
    var speciality: String? = nil
    var category: String? = nil
    var locationAddress = ""
    var locationCity = ""
    let startDate: String
    let endDate: String
    let workingWeekdays: [Int]
    let startTime: String
    let endTime: String
    /// Agorot.
    let dailyWage: Int
    var seatCount = 1
}

struct CoverNoteRequest: Encodable { let coverNote: String }
struct ReasonBody: Encodable { let reason: String }
struct ExcuseRequest: Encodable { let kind: String; var note = "" }
struct DeclarePeriodRequest: Encodable { let transactionReference: String }
struct ConfirmPeriodRequest: Encodable { let password: String? }
struct ReportPeriodRequest: Encodable { let category: String; var description = "" }
struct SettlePeriodRequest: Encodable { let action: String; let reviewNotes: String }
struct ExtensionRequestBody: Encodable { let reasonKind: String; let requestedUntil: String; var note = "" }
struct QualificationUpdateRequest: Encodable {
    let educationLevel: String
    let speciality: String?
    let graduationYear: Int?
    let yearsExperience: Int?
    let syndicateName: String
    let syndicateNumber: String
    let referenceName: String
    let referencePhone: String
}
struct ConsentBody: Encodable { let kind: String; let given: Bool }
