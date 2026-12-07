import Foundation

/// «صندوق وَثْب»: the fund admin API (docs/FUND.md).
extension API {
    private static var fund: APIClient { .shared }

    static func fundCampaigns() async throws -> [FundCampaign] { try await fund.get("admin/fund/campaigns/") }

    static func createCampaign(_ r: CampaignCreateRequest) async throws -> FundCampaign {
        try await fund.post("admin/fund/campaigns/", r)
    }

    static func setCampaignStatus(_ id: Int, _ status: String) async throws -> FundCampaign {
        try await fund.post("admin/fund/campaigns/\(id)/status/", StatusRequest(status: status))
    }

    /// state: in_transit | received | unassigned (nil: all).
    static func fundDonations(state: String?) async throws -> [FundDonation] {
        try await fund.get("admin/fund/donations/", query: state.map { ["state": $0] } ?? [:])
    }

    static func setDonationCategory(_ id: Int, _ category: String) async throws -> FundDonation {
        try await fund.post("admin/fund/donations/\(id)/category/", CategoryRequest(category: category))
    }

    static func newDonationReference(_ id: Int) async throws -> FundDonation {
        try await fund.post("admin/fund/donations/\(id)/new-reference/")
    }

    static func fundTransfers() async throws -> [FundTransfer] { try await fund.get("admin/fund/transfers/") }

    static func recordTransfer(_ r: TransferCreateRequest) async throws -> FundTransfer {
        try await fund.post("admin/fund/transfers/", r)
    }

    static func fundPools() async throws -> FundPools { try await fund.get("admin/fund/pools/") }

    static func fundOutbox() async throws -> [FundOutboxEmail] { try await fund.get("admin/fund/outbox/") }

    static func fundSettings() async throws -> FundSettingsData { try await fund.get("admin/fund/settings/") }

    static func saveFundSettings(_ s: FundSettingsData) async throws -> FundSettingsData {
        try await fund.patch("admin/fund/settings/", s)
    }

    /// The demo service only: a signed donation through the real webhook handler.
    static func simulateDonation(_ r: SimulateDonationRequest) async throws -> FundDonation {
        try await fund.post("admin/fund/demo/simulate-donation/", r)
    }
}
