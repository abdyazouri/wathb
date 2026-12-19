import Foundation

/// «الرصيد المحجوز» (backend reserve/): the business's reserved balance for supported days, and the admin's
/// top-ups, payouts (manual mode), refunds, weeks and reconciliation. Amounts in agorot; times in Gaza.
extension API {
    private static var reserveClient: APIClient { .shared }

    // MARK: Business

    static func reserve() async throws -> ReserveSummary { try await reserveClient.get("programmes/reserve/") }

    static func notifyReserveTransfer(_ r: ReserveTransferNotice) async throws -> ReserveClaimAck {
        try await reserveClient.post("programmes/reserve/notify-transfer/", r)
    }

    static func requestReserveRefund(programme: Int) async throws -> ReserveRefund {
        try await reserveClient.post("programmes/reserve/refund/", ProgrammeIdRequest(programme: programme))
    }

    // MARK: Admin

    static func reserveTopUps() async throws -> ReserveTopUps { try await reserveClient.get("admin/reserve/topups/") }

    static func recordReserveTopUp(_ r: ReserveTopUpRequest) async throws -> ReserveTopUpResult {
        try await reserveClient.post("admin/reserve/topups/", r)
    }

    static func voidReserveTopUp(_ id: Int, reason: String) async throws -> ReserveTopUp {
        try await reserveClient.post("admin/reserve/topups/\(id)/void/", ReasonRequest(reason: reason))
    }

    static func rejectReserveClaim(_ id: Int, note: String) async throws -> ReserveClaim {
        try await reserveClient.post("admin/reserve/claims/\(id)/reject/", NoteRequest(note: note))
    }

    static func reservePayouts(status: String? = nil) async throws -> [ReservePayout] {
        try await reserveClient.get("admin/reserve/payouts/", query: status.map { ["status": $0] } ?? [:])
    }

    /// via "jawwal_ussd" (PayoutDial.via): sent through Jawwal Pay's transfer code, where the reference is optional.
    static func reservePayoutSent(_ id: Int, reference: String, fee: Int, via: String? = nil) async throws -> ReservePayout {
        try await reserveClient.post("admin/reserve/payouts/\(id)/sent/", ReferenceFeeRequest(reference: reference, fee: fee, via: via))
    }

    static func reservePayoutFailed(_ id: Int, reason: String) async throws -> ReservePayout {
        try await reserveClient.post("admin/reserve/payouts/\(id)/failed/", ReasonRequest(reason: reason))
    }

    /// decision: "pay" | "release", once no dispute is open on the day.
    static func reservePayoutDecide(_ id: Int, decision: String, note: String) async throws -> ReservePayout {
        try await reserveClient.post("admin/reserve/payouts/\(id)/decide/", DecisionRequest(decision: decision, note: note))
    }

    static func payoutAction(_ id: Int, key: String) async throws -> ServerActionResult {
        try await reserveClient.post("admin/reserve/payouts/\(id)/actions/\(key)/")
    }

    static func payoutBatchAction(key: String) async throws -> ServerActionResult {
        try await reserveClient.post("admin/reserve/payouts/batch/\(key)/")
    }

    static func reserveRefunds(status: String = "DUE") async throws -> [ReserveRefund] {
        try await reserveClient.get("admin/reserve/refunds/", query: ["status": status])
    }

    static func reserveRefundSent(_ id: Int, reference: String, fee: Int, destination: String?) async throws -> ReserveRefund {
        try await reserveClient.post("admin/reserve/refunds/\(id)/sent/",
                                     RefundSentRequest(reference: reference, fee: fee, destinationWallet: destination))
    }

    static func reserveRefundCancel(_ id: Int, reason: String) async throws -> ReserveRefund {
        try await reserveClient.post("admin/reserve/refunds/\(id)/cancel/", ReasonRequest(reason: reason))
    }

    static func reserveWeeks() async throws -> [ReserveWeekRow] { try await reserveClient.get("admin/reserve/weeks/") }

    static func reserveRules() async throws -> ReserveRules { try await reserveClient.get("admin/reserve/rules/") }

    static func reserveReconciliation() async throws -> ReserveReconciliation {
        try await reserveClient.get("admin/reserve/reconciliation/")
    }

    static func recordReserveCount(_ balances: [AccountBalance], note: String) async throws -> ReserveCount {
        try await reserveClient.post("admin/reserve/reconciliation/", CountRequest(balances: balances, note: note))
    }

    static func addMoneyAccount(name: String, kind: String, last4: String) async throws -> MoneyAccountRow {
        try await reserveClient.post("admin/reserve/accounts/", MoneyAccountRequest(name: name, kind: kind, last4: last4))
    }

    static func recordOperating(kind: String, amount: Int, reference: String, note: String) async throws -> OperatingAck {
        try await reserveClient.post("admin/reserve/operating/",
                                     OperatingRequest(kind: kind, amount: amount, reference: reference, note: note))
    }
}

// MARK: - Requests

struct ProgrammeIdRequest: Encodable { let programme: Int }
struct ReferenceFeeRequest: Encodable { let reference: String; let fee: Int; var via: String? = nil }
struct DecisionRequest: Encodable { let decision: String; let note: String }
struct RefundSentRequest: Encodable { let reference: String; let fee: Int; let destinationWallet: String? }
struct AccountBalance: Encodable { let account: Int; let balance: Int }
struct CountRequest: Encodable { let balances: [AccountBalance]; let note: String }
struct MoneyAccountRequest: Encodable { let name: String; let kind: String; let last4: String }
struct OperatingRequest: Encodable { let kind: String; let amount: Int; let reference: String; let note: String }

struct ReserveTransferNotice: Encodable {
    let programme: Int
    let amount: Int
    let reference: String
    let sourceWallet: String
}

struct ReserveTopUpRequest: Encodable {
    let business: Int
    let programme: Int
    let amountSent: Int
    let fee: Int
    let receivedOn: String
    let reference: String
    let sourceWallet: String
    let sourceProvider: String
    var claim: Int? = nil
}

// MARK: - Shared shapes

struct NamedRef: Decodable, Hashable { let id: Int; let name: String }

struct ReserveSeat: Decodable, Identifiable, Hashable {
    let id: Int
    let weekId: Int
    let programme: NamedRef
    let firstDay: String
    let lastDay: String
    let workDays: Int
    let capacity: Int
    let share: Money
    let requested: Money
    let committed: Money
    let used: Money
    let status: String
    let statusDisplay: String
    let deadline: String
    let weekStatus: String
    let replacement: Bool
    /// Present in the admin's week list.
    var business: NamedRef? = nil

    /// What the business still has to transfer before the deadline (nothing once funded).
    var stillToPay: Int { status == "INVITED" ? requested.amount : 0 }
}

struct ReserveRefund: Decodable, Identifiable, Hashable {
    let id: Int
    let amount: Money
    let fee: Money
    let status: String
    let statusDisplay: String
    let reason: String
    let dueBy: String?
    let destinationWallet: String
    let destinationProvider: String
    let reference: String
    let sentAt: String?
    let overdue: Bool
    var business: NamedRef? = nil
    var programme: NamedRef? = nil
}

// MARK: - Business

struct ReserveSummary: Decodable {
    struct Merchant: Decodable, Hashable { let wallet: String; let provider: String }
    let enabled: Bool
    let merchant: Merchant
    let accounts: [ReserveAccount]
    /// The server decides whether the business sees «الرصيد المحجوز» (the setting, its programme, money left).
    let show: Bool
    /// Every rule sentence (deadlines, fees) comes from the server (backend reserve/texts.py).
    let texts: [String: String]

    var visible: Bool { show }

    func text(_ key: String) -> String { texts[key] ?? "" }
}

struct ReserveAccount: Decodable, Identifiable, Hashable {
    struct Entry: Decodable, Identifiable, Hashable {
        let id: Int
        let kind: String
        let kindDisplay: String
        let amount: Money
        let at: String
    }
    let id: Int
    let programme: NamedRef
    let free: Money
    let committed: Money
    let held: Money
    let total: Money
    let seats: [ReserveSeat]
    let refunds: [ReserveRefund]
    let entries: [Entry]
    /// «أعيدوا رصيدي»: the confirmation, with the amount, the deadline and who bears the fee (from the server).
    let refundConfirm: String
    /// Paying the share through a provider: the card the server sends (null until it is on).
    var collect: ServerCard? = nil

    var openSeat: ReserveSeat? { seats.first { $0.status == "INVITED" } }
    var dueRefund: ReserveRefund? { refunds.first { $0.status == "DUE" } }
}

struct ReserveClaimAck: Decodable { let id: Int; let status: String }

// MARK: - Admin

struct ReserveClaim: Decodable, Identifiable, Hashable {
    let id: Int
    let business: NamedRef
    let programme: NamedRef
    let amount: Money
    let reference: String
    let sourceWallet: String
    let status: String
    let createdAt: String
}

struct ReserveTopUp: Decodable, Identifiable, Hashable {
    let id: Int
    let business: NamedRef
    let programme: NamedRef
    let amountSent: Money
    let fee: Money
    let amountCredited: Money
    let receivedOn: String
    let reference: String
    let sourceWallet: String
    let sourceProvider: String
    let voided: Bool
    let voidReason: String
}

struct ReserveTopUps: Decodable { let claims: [ReserveClaim]; let topups: [ReserveTopUp] }
struct ReserveTopUpResult: Decodable { let topup: ReserveTopUp }

struct ReservePayout: Decodable, Identifiable, Hashable {
    struct Worker: Decodable, Hashable { let id: String?; let name: String }
    struct Transfer: Decodable, Hashable {
        let reference: String
        let fee: Money
        let sentAt: String
        let failed: Bool
        let failedReason: String
    }
    let id: Int
    let status: String
    let statusDisplay: String
    let shortReason: String
    let workDate: String
    let programme: NamedRef
    let business: NamedRef
    let worker: Worker
    let wage: Money
    let businessShare: Money
    let supportShare: Money
    let payeeWallet: String
    let payeeProvider: String
    let payeeProviderName: String
    let dueAt: String
    let overdue: Bool
    let wageStatus: String
    var disputeOpen: Bool? = nil
    var decisionNote: String? = nil
    /// Provider buttons the server offers for this payout (none until a provider is on).
    var actions: [ServerAction]? = nil
    let transfers: [Transfer]

    /// Why it waits, in a line (SHORT and HELD).
    var waitingLine: String? {
        switch status {
        case "SHORT":
            return shortReason == "support" ? "لا يكفيه دعم البرنامج لهذا الأسبوع بعد." : "لا يكفيه رصيد المنشأة المحجوز بعد."
        case "HELD":
            return disputeOpen == true ? "على هذا اليوم اعتراض مفتوح: لا تحويل حتى يُحسم." : "حُسم الاعتراض: قرّر الدفع أو التحرير."
        default:
            return nil
        }
    }
}

struct ReserveWeekRow: Decodable, Identifiable, Hashable {
    let id: Int
    let programme: NamedRef
    let firstDay: String
    let lastDay: String
    let workDays: Int
    let status: String
    let statusDisplay: String
    let deadline: String
    let replacementDeadline: String
    let closesAt: String
    let supportReserved: Money
    let supportUsed: Money
    let seats: [ReserveSeat]
}

struct MoneyAccountRow: Decodable, Identifiable, Hashable {
    let id: Int
    let name: String
    let kind: String
    let kindDisplay: String
    let last4: String
    let active: Bool
    let lastBalance: Money?
    let lastAsOf: String?
}

struct ReserveCount: Decodable, Identifiable, Hashable {
    struct Snapshot: Decodable, Hashable { let account: String; let balance: Money }
    let id: Int
    let asOf: String
    let appTotal: Money
    let snapshotTotal: Money
    let difference: Money
    let matches: Bool
    let note: String
    let snapshots: [Snapshot]
}

struct ReserveReconciliation: Decodable {
    struct Due: Decodable {
        struct Week: Decodable, Identifiable, Hashable { let id: Int; let programme: String; let closedAt: String; let overdue: Bool }
        let reconcileWeeks: [Week]
        let payoutsOverdue: Int
        let payoutsShort: Int
        let refundsOverdue: Int
    }
    let holdings: [String: Money]
    let due: Due
    let accounts: [MoneyAccountRow]
    let counts: [ReserveCount]

    static let parts: [(key: String, label: String)] = [
        ("fund", "صندوق وَثْب"), ("fund_fees", "رسوم الصندوق"), ("wathb_programmes", "برامج «وَثْب يدفع عنكم»"),
        ("reserved_balances", "الأرصدة المحجوزة للمنشآت"), ("operating", "مال وَثْب التشغيلي"),
    ]

    /// Dictionary keys stay as the server sends them (as in ReconciliationReport.sections).
    func holding(_ key: String) -> Money? { holdings[key] }
}

struct OperatingAck: Decodable { let id: Int; let kind: String; let amount: Money }

/// The admin's rule sentences (fees, deadlines), from the server; loaded by «الرصيد المحجوز» and kept for its screens.
struct ReserveRules: Decodable {
    let texts: [String: String]
    /// Batch payouts through the provider, offered by the server (none until it is on).
    var payoutBatchActions: [ServerAction]? = nil
}

@MainActor
enum ReserveAdminTexts {
    private(set) static var texts: [String: String] = [:]
    private(set) static var batchActions: [ServerAction] = []

    static func load() async {
        if let rules = try? await API.reserveRules() {
            texts = rules.texts
            batchActions = rules.payoutBatchActions ?? []
        }
    }

    static func text(_ key: String) -> String { texts[key] ?? "" }
}

// MARK: - Formatting

enum ReserveFormat {
    /// "2026-12-19T16:00:00+00:00" → "١٩ ديسمبر ٢٠٢٦، ٦:٠٠ مساءً" in Gaza time.
    static func moment(_ iso: String?) -> String {
        guard let iso, let date = ISO8601DateFormatter.flexible(iso) else { return ArabicFormat.date(iso) }
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "Asia/Gaza")
        f.dateFormat = "yyyy-MM-dd'T'HH:mm"
        let local = f.string(from: date)
        return "\(ArabicFormat.date(local))، \(ArabicFormat.time(String(local.suffix(5))))"
    }

    /// 8500 agorot → "85" / "85.50": what is typed in a wallet app.
    static func plain(_ agorot: Int) -> String {
        agorot % 100 == 0 ? String(agorot / 100) : String(format: "%d.%02d", agorot / 100, agorot % 100)
    }
}
