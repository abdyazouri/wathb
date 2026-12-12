import Foundation

/// «وَثْب يدفع عنكم»: the programme's balance for the admin (backend programmes/wathb_api.py). Amounts in agorot.
extension API {
    private static var money: APIClient { .shared }

    static func wathbMoney(_ programme: Int) async throws -> WathbMoney {
        try await money.get("admin/programmes/\(programme)/money/")
    }

    static func recordIncoming(_ programme: Int, _ r: MoneyEntryRequest) async throws -> WathbMoney {
        try await money.post("admin/programmes/\(programme)/money/incoming/", r)
    }

    static func recordReturn(_ programme: Int, _ r: MoneyEntryRequest) async throws -> WathbMoney {
        try await money.post("admin/programmes/\(programme)/money/returns/", r)
    }

    static func keepForNext(_ programme: Int, note: String) async throws -> WathbMoney {
        try await money.post("admin/programmes/\(programme)/money/keep-for-next/", NoteRequest(note: note))
    }

    static func carry(_ programme: Int, to: Int, amount: Int) async throws -> WathbMoney {
        try await money.post("admin/programmes/\(programme)/money/carry/", CarryRequest(toProgramme: to, amount: amount))
    }

    static func cancelProgramme(_ programme: Int, note: String) async throws -> WathbMoney {
        try await money.post("admin/programmes/\(programme)/money/cancel/", NoteRequest(note: note))
    }

    static func voidMoneyEntry(_ programme: Int, entry: Int, reason: String) async throws -> WathbMoney {
        try await money.post("admin/programmes/\(programme)/money/entries/\(entry)/void/", ReasonRequest(reason: reason))
    }
}

struct MoneyEntryRequest: Encodable {
    let amount: Int
    let onDate: String
    let reference: String
    var note: String? = nil
}

struct CarryRequest: Encodable { let toProgramme: Int; let amount: Int }
struct ReasonRequest: Encodable { let reason: String }

struct WathbMoney: Decodable {
    struct Balance: Decodable {
        let budget, incoming, paid, returned, carriedOut, held, openDays, heldForDisputes, returnable, spendCap,
            keptForNext: Money
        let fundedOn: String?
        let cancelledOn: String?
        let lastDay: String
        let closesOn: String
        let returnDeadline: String
        let returnDue: Bool
        let overdue: Bool
        let keepForNext: PayoutConsent?
        let feeLine: String
    }

    struct Entry: Decodable, Identifiable, Hashable {
        struct Other: Decodable, Hashable { let id: Int; let name: String }
        let id: Int
        let kind: String
        let kindDisplay: String
        let amount: Money
        let onDate: String
        let reference: String
        let note: String
        let otherProgramme: Other?
        let voided: Bool
        let voidReason: String
    }

    struct Payment: Decodable, Identifiable, Hashable {
        struct Business: Decodable, Hashable { let id: Int; let name: String }
        let id: Int
        let workDate: String
        let business: Business
        let workers: Int
        let amount: Money
        let reference: String
        let businessStatusDisplay: String
    }

    let balance: Balance
    let entries: [Entry]
    let payments: [Payment]

    /// The banner on the programme page: the return deadline, or money held for the next programme.
    var notice: String? {
        let b = balance
        if b.overdue { return "فات موعد الإعادة (\(ArabicFormat.date(b.returnDeadline))): أعِد \(b.returnable.display) إلى المؤسسة." }
        if b.returnDue { return "أعِد \(b.returnable.display) إلى المؤسسة قبل \(ArabicFormat.date(b.returnDeadline))." }
        if b.keepForNext != nil, b.keptForNext.amount > 0 {
            return "\(b.keptForNext.display) محجوز للبرنامج القادم بطلب المؤسسة: انقله أو أعِده."
        }
        return nil
    }
}
