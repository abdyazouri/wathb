import Foundation

/// «الرسائل النصية»: SMS through HotSMS (/api/v1/admin/sms/). The webhook URL and its key never reach the app.
extension API {
    private static var sms: APIClient { .shared }

    static func smsSummary() async throws -> SmsSummary { try await sms.get("admin/sms/summary/") }

    static func smsMessages() async throws -> [SmsMessageInfo] { try await sms.get("admin/sms/messages/") }

    /// A fixed short text to the signed-in admin's own registered phone, sent now.
    static func sendTestSms() async throws -> SmsTestResult { try await sms.post("admin/sms/test/") }

    /// HotSMS's summary for a text (segments, cost, can_send): nothing is sent or charged.
    static func previewSms(text: String) async throws -> SmsPreview {
        try await sms.post("admin/sms/preview/", SmsPreviewRequest(text: text))
    }

    /// «إعادة الإرسال» for a FAILED or UNKNOWN message: a new message linked to the old one. UNKNOWN needs
    /// confirmUnknown (it may arrive twice).
    static func resendSms(_ id: Int, confirmUnknown: Bool) async throws -> SmsMessageInfo {
        try await sms.post("admin/sms/messages/\(id)/resend/", SmsResendRequest(confirmUnknown: confirmUnknown))
    }

    /// The server builds the URL from its own settings, saves it at HotSMS and asks for a test report.
    static func connectSmsWebhook() async throws -> SmsConnectResult { try await sms.post("admin/sms/webhook/connect/") }
}

struct SmsSummary: Decodable {
    struct Account: Decodable {
        let credits: String
        let creditsLow: Bool
        let webhookState: String
        let webhookDisplay: String
        let checkedAt: String?
        let error: String
    }
    struct Count: Decodable, Identifiable {
        let state: String?
        let status: String?
        let display: String
        let count: Int
        var id: String { state ?? status ?? display }
    }
    struct Counts: Decodable {
        let states: [Count]
        let deliveries: [Count]
    }
    let enabled: Bool
    let problem: String
    let configured: Bool
    let sender: String
    let wageReminders: Bool
    let lowCreditThreshold: Int
    let canConnectWebhook: Bool
    let account: Account
    let last7Days: Counts
    /// Phone codes against the global cap (absent from a server before it).
    let phoneCodes: PhoneCodes?

    struct PhoneCodes: Decodable {
        let lastHour: Int
        let last24h: Int
        let hourlyCap: Int
        let dailyCap: Int

        /// The server sends "last_24h", which .convertFromSnakeCase turns into "last24H" (it capitalizes "24h"):
        /// read under that name, or the whole «الرسائل النصية» screen fails ("ردّ غير متوقع من الخادم.").
        enum CodingKeys: String, CodingKey {
            case lastHour, hourlyCap, dailyCap
            case last24h = "last24H"
        }
    }
}

struct SmsMessageInfo: Decodable, Identifiable {
    let id: Int
    let phone: String
    let purpose: String
    let purposeDisplay: String
    let state: String
    let stateDisplay: String
    let deliveryStatus: String
    let deliveryDisplay: String
    let attempts: Int
    let lastError: String
    let createdAt: String
    let sentAt: String?
    let deliveryReportedAt: String?
    let canResend: Bool?
    let resendOf: Int?
}

struct SmsResendRequest: Encodable { let confirmUnknown: Bool }

struct SmsTestResult: Decodable {
    let ok: Bool
    let message: String
}

struct SmsPreviewRequest: Encodable { let text: String }

/// HotSMS's values as it gives them (a number or a string).
struct LooseValue: Decodable {
    let text: String

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if let v = try? c.decode(Int.self) { text = v.arabic }
        else if let v = try? c.decode(Double.self) { text = String(v) }
        else if let v = try? c.decode(Bool.self) { text = v ? "نعم" : "لا" }
        else if let v = try? c.decode(String.self) { text = v }
        else { text = "—" }
    }
}

struct SmsPreview: Decodable {
    let characters: Int
    let segments: LooseValue?
    let cost: LooseValue?
    let canSend: LooseValue?
}

struct SmsConnectResult: Decodable {
    let testOk: Bool
    let message: String
}
