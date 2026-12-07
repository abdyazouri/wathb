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
}

struct FundTransfer: Decodable, Identifiable, Hashable {
    let id: Int
    let receivedOn: String
    let ilsReceived: FundAmount
    let bankReference: String
    let donationsCount: Int
}

struct FundPoolEntry: Decodable, Identifiable, Hashable {
    let id: Int
    let kind: String
    let kindDisplay: String
    let amount: FundAmount
    let donationId: Int?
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
}

struct FundOutboxEmail: Decodable, Identifiable, Hashable {
    let id: Int
    let toEmail: String
    let subject: String
    let body: String
    let kind: String
    let donationId: Int?
    let createdAt: String
}

struct FundSettingsData: Codable, Equatable {
    var feePercent: Int
    var fallbackDays: Int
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
}

struct SimulateDonationRequest: Encodable {
    let email: String
    let firstName: String
    let amount: Int
    let currency: String
    let category: String
}
