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

    static func directDonationOptions() async throws -> DirectDonationOptions {
        try await fund.get("admin/fund/donations/direct/")
    }

    static func recordDirectDonation(_ r: DirectDonationRequest) async throws -> FundDonation {
        try await fund.post("admin/fund/donations/direct/", r)
    }

    /// A direct donation recorded by mistake, before use: reversing entries, never a deletion.
    static func reverseDonation(_ id: Int, reason: String) async throws -> FundDonation {
        try await fund.post("admin/fund/donations/\(id)/reverse/", ReverseRequest(reason: reason))
    }

    /// The business-days «جاهز للدفع» as CSV (wallet, provider, confirmed and counted workers, rate), last 21 days.
    static func dailyReadyFile(programme: Int? = nil) async throws -> Data {
        try await fund.data("admin/fund/daily/ready.csv", query: programme.map { ["programme": String($0)] } ?? [:])
    }

    /// «تم الحل» for a daily payment the business marked «لم يصلني» (a required note).
    static func resolveDailyPayment(_ id: Int, notes: String) async throws -> BusinessDayInfo {
        try await fund.post("admin/fund/daily/payments/\(id)/resolve/", NotesRequest(notes: notes))
    }

    static func fundTransfers() async throws -> [FundTransfer] { try await fund.get("admin/fund/transfers/") }

    static func recordTransfer(_ r: TransferCreateRequest) async throws -> FundTransfer {
        try await fund.post("admin/fund/transfers/", r)
    }

    static func fundPools() async throws -> FundPools { try await fund.get("admin/fund/pools/") }

    static func fundOutbox() async throws -> [FundOutboxEmail] { try await fund.get("admin/fund/outbox/") }

    static func outboxSending() async throws -> OutboxSending { try await fund.get("admin/fund/outbox/sending/") }

    /// «إرسال مرة أخرى»: a failed email gets five new attempts, the first one now.
    static func resendOutboxEmail(_ id: Int) async throws -> FundOutboxEmail {
        try await fund.post("admin/fund/outbox/\(id)/resend/")
    }

    static func sendTestEmail(to: String) async throws -> TestEmailResult {
        try await fund.post("admin/fund/outbox/test/", TestEmailRequest(to: to))
    }

    static func fundSettings() async throws -> FundSettingsData { try await fund.get("admin/fund/settings/") }

    static func saveFundSettings(_ s: FundSettingsData) async throws -> FundSettingsData {
        try await fund.patch("admin/fund/settings/", s)
    }

    /// The demo service only: a signed donation through the real webhook handler.
    static func simulateDonation(_ r: SimulateDonationRequest) async throws -> FundDonation {
        try await fund.post("admin/fund/demo/simulate-donation/", r)
    }

    // MARK: The weekly check

    static func fundCheckPreview() async throws -> CheckPreview { try await fund.get("admin/fund/check/preview/") }

    static func fundCheckHistory() async throws -> [CheckRecord] { try await fund.get("admin/fund/check/history/") }

    /// weekStart (a Saturday): the demo service only.
    static func runFundCheck(weekStart: String?) async throws -> CheckRecord {
        try await fund.post("admin/fund/check/run/", CheckRunRequest(weekStart: weekStart))
    }

    static func fundProgramme(_ id: Int) async throws -> FundProgrammeStatus {
        try await fund.get("admin/fund/programmes/\(id)/")
    }

    static func fundWeek(_ id: Int) async throws -> FundWeekDetail { try await fund.get("admin/fund/weeks/\(id)/") }

    // MARK: Daily support payments

    static func fundDaily(programme: Int? = nil) async throws -> [DailyGroup] {
        try await fund.get("admin/fund/daily/", query: programme.map { ["programme": String($0)] } ?? [:])
    }

    static func payBusinessDay(_ day: BusinessDayInfo, reference: String) async throws -> BusinessDayInfo {
        try await fund.post("admin/fund/daily/pay/", DailyPayRequest(programme: day.programme.id, business: day.business.id,
                                                                     date: day.date, reference: reference))
    }

    /// On the business's word; the worker is told and may dispute.
    static func markAbsent(assignment: String) async throws -> BusinessDayInfo {
        try await fund.post("admin/fund/daily/absent/", AbsentRequest(assignment: assignment))
    }

    /// The demo service only.
    static func settleFundWeekNow(_ id: Int) async throws -> FundWeek {
        try await fund.post("admin/fund/weeks/\(id)/settle-now/")
    }
}
