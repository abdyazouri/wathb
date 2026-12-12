import Foundation

// «صندوق وَثْب»: the fund admin API (/api/v1/admin/fund/, docs/FUND.md). ILS amounts are agorot with an Arabic
// display; donation amounts are minor units of their currency ("25.00 USD").

struct FundAmount: Decodable, Hashable {
    let amount: Int
    let currency: String?
    let display: String
}

struct FundCampaign: Decodable, Identifiable, Hashable {
    let id: Int
    let titleAr: String
    let titleEn: String
    let kind: String
    let kindDisplay: String
    let status: String
    let statusDisplay: String
    let chuffedUrl: String
    let currency: String
    let displayTarget: FundAmount
    let startDate: String?
    let donationsCount: Int
    let raised: FundAmount
}

struct FundDonor: Decodable, Hashable {
    let email: String
    let firstName: String
    let language: String
}

struct FundDonation: Decodable, Identifiable, Hashable {
    let id: Int
    let campaignId: Int
    let campaign: String
    let source: String
    let sourceDisplay: String
    let amount: FundAmount
    let converted: FundAmount?
    let donatedAt: String
    let donor: FundDonor
    let category: String
    let categoryDisplay: String
    let categorySource: String
    let state: String
    let transferId: Int?
    let ilsReceived: FundAmount?
    let hasReference: Bool
    // Direct donations (optional: a server before them sends none of these). campaignId is 0 for a direct one.
    let direct: Bool?
    let walletReference: String?
    let fee: FundAmount?
    let reversed: Bool?
    let reversalReason: String?
    let canReverse: Bool?

    var isDirect: Bool { direct == true }
    var isReversed: Bool { reversed == true }
}

struct FundTransfer: Decodable, Identifiable, Hashable {
    let id: Int
    let receivedOn: String
    let ilsReceived: FundAmount
    let bankReference: String
    let donationsCount: Int
    let direct: Bool?
    // The crypto route (Chuffed → crypto → a broker in Gaza → the fund's wallet): all optional, absent on older servers.
    var currency: String? = nil
    var cryptoTransactionId: String? = nil
    var cryptoAsset: String? = nil
    var cryptoAmount: String? = nil
    var brokerRate: FundAmount? = nil
    var brokerFee: FundAmount? = nil
    var brokerReceiptReference: String? = nil

    var hasRoute: Bool {
        [cryptoTransactionId, cryptoAsset, cryptoAmount, brokerReceiptReference].contains { !($0 ?? "").isEmpty }
            || brokerRate != nil || brokerFee != nil
    }
}

struct FundCategoryOption: Decodable, Hashable {
    let value: String
    let label: String
}

struct DirectDonationOptions: Decodable {
    let categories: [FundCategoryOption]
}

/// «تسجيل تبرع مباشر»: money that reached the fund's wallet without Chuffed.
struct DirectDonationRequest: Encodable {
    let ilsReceived: Int
    let receivedOn: String
    let email: String
    let firstName: String
    let category: String
    let walletReference: String
    let originalAmount: Int?
    let originalCurrency: String?
    let fee: Int
}

struct ReverseRequest: Encodable {
    let reason: String
}

struct FundPoolEntry: Decodable, Identifiable, Hashable {
    let id: Int
    let kind: String
    let kindDisplay: String
    let amount: FundAmount
    let donationId: Int?
    let programme: String?
    let weekStart: String?
    let createdAt: String
}

struct FundPool: Decodable, Identifiable, Hashable {
    let category: String
    let label: String
    let balance: FundAmount
    let entries: [FundPoolEntry]
    var id: String { category }
}

struct FundPools: Decodable {
    struct Transit: Decodable { let count: Int; let byCurrency: [FundAmount] }
    let categories: [FundPool]
    let unassigned: FundAmount
    let unassignedCount: Int
    let inTransit: Transit
    let fees: FundAmount
    let feePercent: Int
    let shortfalls: [FundShortfall]
}

struct FundShortfall: Decodable, Identifiable, Hashable {
    let id: Int
    let programme: String
    let weekStart: String
    let amount: FundAmount
}

struct FundOutboxEmail: Decodable, Identifiable, Hashable {
    let id: Int
    let toEmail: String
    let subject: String
    let body: String
    let kind: String
    let donationId: Int?
    let createdAt: String
    // Sending (optional: a server before it sends none of these).
    let status: String?
    let statusDisplay: String?
    let attempts: Int?
    let sentAt: String?
    let lastError: String?
    let canResend: Bool?
}

/// Whether anything leaves the server now, and if not why (names the variables).
struct OutboxSending: Decodable, Equatable {
    let sending: Bool
    let problem: String
}

struct TestEmailRequest: Encodable {
    let to: String
}

/// «رسالة تجريبية»: the provider's answer in plain Arabic.
struct TestEmailResult: Decodable, Equatable {
    let ok: Bool
    let message: String
    let providerAnswer: String
}

struct FundSettingsData: Codable, Equatable {
    var feePercent: Int
    /// «مهلة الفئة»: hours after the donation (1–168).
    var fallbackHours: Int
    /// Agorot per whole unit of a campaign currency (320 = 3.20 ₪ per dollar), for the thank-you email's estimate
    /// until the first transfer in that currency (0–100000).
    var estimatedRateAgorot: Int
}

// MARK: Requests

struct CampaignCreateRequest: Encodable {
    let titleAr: String
    let titleEn: String
    let kind: String
    let currency: String
    let displayTarget: Int
    let chuffedUrl: String
}

struct StatusRequest: Encodable { let status: String }
struct CategoryRequest: Encodable { let category: String }

struct TransferCreateRequest: Encodable {
    let receivedOn: String
    let ilsReceived: Int
    let bankReference: String
    let donationIds: [Int]?
    let allInTransit: Bool?
    // Optional crypto route; nil is left out of the JSON.
    var cryptoTransactionId: String? = nil
    var cryptoAsset: String? = nil
    var cryptoAmount: String? = nil
    var brokerRateAgorot: Int? = nil
    var brokerFeeAgorot: Int? = nil
    var brokerReceiptReference: String? = nil
}

struct SimulateDonationRequest: Encodable {
    let email: String
    let firstName: String
    let amount: Int
    let currency: String
    let category: String
}


// MARK: - The weekly check («فحص الأربعاء»)

struct CheckWaitingProgramme: Decodable, Identifiable, Hashable {
    let programmeId: Int
    let name: String
    let institution: String?
    let quorum: FundAmount
    let checksWaited: Int
    let coveragePercent: Int?
    let wouldActivate: Bool?
    var id: Int { programmeId }
}

struct CheckPreviewCategory: Decodable, Identifiable {
    let category: String
    let categoryDisplay: String
    let balance: FundAmount
    let note: String
    let waiting: [CheckWaitingProgramme]
    let wouldReserve: FundAmount
    let balanceAfter: FundAmount
    var id: String { category }
}

struct CheckPreview: Decodable {
    let targetWeek: String
    let canRunNow: Bool
    let demoMode: Bool
    let checkTime: String
    let categories: [CheckPreviewCategory]
}

struct CheckLogCategory: Decodable, Identifiable {
    let category: String
    let categoryDisplay: String
    let balanceBefore: FundAmount
    let reserved: FundAmount
    let balanceAfter: FundAmount
    let chosen: [Int]
    let waiting: [CheckWaitingProgramme]
    let note: String
    var id: String { category }
}

struct CheckRecord: Decodable, Identifiable {
    let id: Int
    let targetWeek: String
    let triggerDisplay: String
    let runAt: String
    let categories: [CheckLogCategory]
}

struct QuorumBusiness: Decodable, Identifiable, Hashable {
    let businessId: Int
    let name: String
    let capacity: Int
    let days: Int
    let workerDays: Int
    var id: Int { businessId }
}

struct QuorumDetails: Decodable {
    let supportPerDay: FundAmount
    let operatingDays: Int
    let workerDays: Int
    let businesses: [QuorumBusiness]
}

struct FundWeek: Decodable, Identifiable, Hashable {
    let id: Int
    let weekStart: String
    let weekEnd: String
    let status: String
    let statusDisplay: String
    let reserved: FundAmount
    let held: FundAmount
    let due: FundAmount
    let paid: FundAmount
    let released: FundAmount
    let settlesOn: String
}

struct FundProgrammeStatus: Decodable {
    let state: String
    let stateDisplay: String
    let targetWeek: String
    let quorum: FundAmount
    let quorumDetails: QuorumDetails
    let checksWaited: Int
    let categoryBalance: FundAmount
    let weeks: [FundWeek]
}

struct FundLinePayment: Decodable, Hashable {
    let amount: FundAmount
    let reference: String
    let businessStatus: String
}

struct FundLine: Decodable, Identifiable, Hashable {
    let id: String
    let business: String
    let verifiedDays: Int
    let adjustmentDays: Int
    let amountDue: FundAmount
    let status: String
    let payment: FundLinePayment?
    let canPay: Bool
}

struct FundWeekDetail: Decodable {
    let id: Int
    let weekStart: String
    let weekEnd: String
    let status: String
    let statusDisplay: String
    let reserved: FundAmount
    let held: FundAmount
    let due: FundAmount
    let paid: FundAmount
    let released: FundAmount
    let settlesOn: String
    let programmeId: Int
    let programme: String
    let lines: [FundLine]
}

struct CheckRunRequest: Encodable { let weekStart: String? }


// MARK: - Daily support payments («الدفع اليومي»)

struct DailyWorker: Decodable, Identifiable, Hashable {
    struct Call: Decodable, Hashable { let name: String; let phone: String }
    let assignmentId: String
    let name: String
    let status: String
    let statusDisplay: String
    let call: Call?
    /// The worker's evening reminder SMS, when one was queued (absent from a server before SMS).
    let reminderSms: ReminderSms?
    var id: String { assignmentId }

    struct ReminderSms: Decodable, Hashable {
        let state: String
        let deliveryStatus: String
        let display: String
        let failed: Bool
    }
}

struct BusinessDayInfo: Decodable, Identifiable, Hashable {
    struct Ref: Decodable, Hashable { let id: Int; let name: String }
    struct Business: Decodable, Hashable { let id: Int; let name: String; let capacity: Int? }
    struct Wallet: Decodable, Hashable { let number: String; let provider: String }
    struct Paid: Decodable, Hashable {
        let reference: String
        let recordedAt: String
        /// The business's answer (absent from an older server): PENDING / CONFIRMED / NOT_RECEIVED.
        let businessStatus: String?
        let businessStatusDisplay: String?
        /// For «تم الحل» (absent from an older server).
        var id: Int? = nil
        var adminResolvedAt: String? = nil
        var adminResolutionNotes: String? = nil

        /// «لم يصلني» still open: the admin can mark it resolved.
        var canResolve: Bool { id != nil && businessStatus == "NOT_RECEIVED" && adminResolvedAt == nil }
    }
    let key: String
    let programme: Ref
    let business: Business
    let date: String
    let state: String
    let stateDisplay: String
    let confirmed: Int
    let counted: Int
    let workersTotal: Int
    let rate: FundAmount
    let amount: FundAmount
    let wallet: Wallet?
    let payment: Paid?
    /// Why a ready day cannot be paid now (e.g. «يتجاوز المبلغ المحجوز لهذا الأسبوع»).
    let blockedReason: String?
    let workers: [DailyWorker]
    var id: String { key }
}

struct DailyGroup: Decodable, Identifiable {
    let date: String
    let days: [BusinessDayInfo]
    var id: String { date }
}

struct DailyPayRequest: Encodable { let programme: Int; let business: Int; let date: String; let reference: String }
struct AbsentRequest: Encodable { let assignment: String }
