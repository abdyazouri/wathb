import Foundation

// «المؤسسات والبرامج» (admin): the admin API of docs/PROGRAMMES.md. Amounts are agorot; each comes with the
// server's Arabic display («٢٠٨٠ ₪»).

struct Money: Decodable, Hashable {
    let amount: Int
    let display: String
}

struct InstitutionRef: Decodable, Hashable, Identifiable {
    let id: Int
    let name: String
    let kind: String
    let kindDisplay: String
}

struct InstitutionRow: Decodable, Hashable, Identifiable {
    let id: Int
    let name: String
    let kind: String
    let kindDisplay: String
    let membersCount: Int?
    let programmesCount: Int?

    var ref: InstitutionRef { InstitutionRef(id: id, name: name, kind: kind, kindDisplay: kindDisplay) }
}

struct InstitutionMember: Decodable, Hashable, Identifiable {
    let id: Int
    let name: String
    let email: String
    let role: String
    let roleDisplay: String
    let language: String
    let isActive: Bool
    let hasPassword: Bool
}

struct InstitutionDetail: Decodable {
    let id: Int
    let name: String
    let kind: String
    let kindDisplay: String
    let members: [InstitutionMember]
    let programmes: [ProgrammeInfo]
}

/// A member and their one-time set-password link: shown once, never stored.
struct MemberLink: Decodable {
    let member: InstitutionMember
    let setPasswordLink: String
    let linkValidHours: Int
}

struct ProgrammeMembership: Decodable, Hashable, Identifiable {
    let id: Int
    let businessId: Int
    let name: String
    let joinedOn: String
    let leftOn: String?
    let weeklyCap: Int?
    let capacity: Int?
    /// The business agreed that the institution sees its support wallet in the FINANCE payments file (absent from
    /// an older server).
    var payoutWalletConsent: PayoutConsent? = nil
}

struct PayoutConsent: Decodable, Hashable {
    let at: String
    let note: String
}

struct ProgrammeInfo: Decodable, Hashable, Identifiable {
    let id: Int
    let name: String
    let institution: InstitutionRef
    let fundingPath: String
    let fundingPathDisplay: String
    let category: String
    let categoryDisplay: String
    let startDate: String
    let endDate: String
    let stage: String
    let referenceDailyWage: Money
    let supportPerDay: Money
    let operatingDaysPerWeek: Int
    let supportBudget: Money
    let eligibility: String
    let eligibilityDisplay: String
    let sharePaymentMethod: String
    let businesses: [ProgrammeMembership]?
    /// INSTITUTION or WATHB («وَثْب يدفع عنكم»); absent from an older server.
    var payer: String? = nil
    var payerDisplay: String? = nil
    var cancelledOn: String? = nil
    /// The server says the admin may cancel it before its start (any programme); absent from an older server.
    var canCancel: Bool? = nil

    var wathbPays: Bool { payer == "WATHB" && fundingPath != "FUND" }
    /// «إلغاء البرنامج قبل بدايته» shows only when the server sends can_cancel == true.
    var showsCancel: Bool { canCancel == true }
    var isCancelled: Bool { cancelledOn != nil }
}

struct SuggestedBusiness: Decodable, Hashable, Identifiable {
    let id: Int
    let name: String
    let capacity: Int
    let supportedDays30: Int
}

struct ProgrammeSummary: Decodable {
    struct Days: Decodable { let total, verified, otherProof, pending, awaitingAck, openDispute: Int }
    /// A placement programme only: the portal dashboard's day numbers (recorded = unpaid + awaiting + disputed).
    struct PlacementDays: Decodable { let recorded, unpaid, awaiting, disputed, verified, otherProof, absent, excused, open, outside: Int }
    struct Workers: Decodable { let listed, worked, minDays, maxDays: Int }
    struct Businesses: Decodable { let active, participating: Int }
    struct Budget: Decodable { let amount: Int; let display: String; let used: Money; let percent: Int }
    struct Week: Decodable, Identifiable { let number: Int; let start: String; let verifiedDays: Int; var id: Int { number } }
    struct Attention: Decodable { let openDisputes, unpaidLines, unconfirmedPayments, notReceived, awaitingAck: Int }

    let stage: String
    let weekNumber: Int
    let weeksTotal: Int
    let days: Days
    let wagesPaid: Money
    let workers: Workers
    let businesses: Businesses
    let supportDue: Money
    let supportPaid: Money
    let budget: Budget
    let weeks: [Week]
    let attention: Attention
    var placements: PlacementDays? = nil
}

struct SimulatedWeek: Decodable {
    let weekNumber: Int
    let weekStart: String
    let daysCreated: Int
    let workersCreated: Int
}

// MARK: Requests

struct InstitutionCreateRequest: Encodable { let name: String; let kind: String }
struct MemberCreateRequest: Encodable { let name: String; let email: String; let role: String; let language: String }

struct ProgrammeCreateRequest: Encodable, Equatable {
    let name: String
    let institution: Int
    let fundingPath: String
    let category: String
    let startDate: String
    let endDate: String
    let referenceDailyWage: Int
    let supportPerDay: Int
    let operatingDaysPerWeek: Int
    let supportBudget: Int
    /// "WATHB" for «وَثْب يدفع عنكم»; nil (left out) for the institution paying itself.
    var payer: String? = nil
}

/// Only the fields that changed are sent (nil is left out).
struct ProgrammePatchRequest: Encodable, Equatable {
    var name: String?
    var category: String?
    var startDate: String?
    var endDate: String?
    var referenceDailyWage: Int?
    var supportPerDay: Int?
    var operatingDaysPerWeek: Int?
    var supportBudget: Int?

    var isEmpty: Bool { self == ProgrammePatchRequest() }
}

struct BusinessIdsRequest: Encodable { let businessIds: [Int] }
struct LeaveRequest: Encodable { let leftOn: String? }
struct NoteRequest: Encodable { let note: String }
struct NotesRequest: Encodable { let notes: String }
struct SimulateWeekRequest: Encodable { let programme: Int }
/// capacity null clears it, so it is always sent.
struct ProgrammeProfileRequest: Encodable {
    let category: String
    let capacity: Int?
    let publicNameConsent: Bool
    let supportWallet: String
    let supportWalletProvider: String

    private enum CodingKeys: String, CodingKey {
        case category, capacity, publicNameConsent, supportWallet, supportWalletProvider
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(category, forKey: .category)
        try c.encode(capacity, forKey: .capacity)
        try c.encode(publicNameConsent, forKey: .publicNameConsent)
        try c.encode(supportWallet, forKey: .supportWallet)
        try c.encode(supportWalletProvider, forKey: .supportWalletProvider)
    }
}
struct ProgrammeProfile: Decodable {
    let category: String
    let capacity: Int?
    let publicNameConsent: Bool?
    let supportWallet: String?
    let supportWalletProvider: String?
}
