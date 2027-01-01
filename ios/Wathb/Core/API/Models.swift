import Foundation

// Server JSON is snake_case; APIClient decodes with .convertFromSnakeCase, so
// `wage_obligation_id` arrives as `wageObligationId`. Shapes match android ApiModels.kt.

// MARK: - Auth

struct LoginRequest: Encodable { let phone: String; let password: String }
struct TokenPair: Decodable { let access: String; let refresh: String }
struct RefreshRequest: Encodable { let refresh: String }
struct RefreshResponse: Decodable { let access: String; let refresh: String? }
struct PasswordRequest: Encodable { let password: String }
struct ConsentRequest: Encodable { let consentVersion: Int }
struct ChangePasswordRequest: Encodable { let currentPassword: String; let newPassword: String }
/// Shown once to the admin; never stored or logged.
struct TemporaryPasswordResponse: Decodable { let temporaryPassword: String }

struct RegisterWorkerRequest: Encodable {
    let phone: String
    let password: String
    let role = "WORKER"
    let fullName: String
    let consentVersion: Int
    /// From «تأكيد الرقم» at registration (only when sms_otp_enabled); not sent when nil.
    var phoneToken: String? = nil
}

struct RegisterBusinessRequest: Encodable {
    let phone: String
    let password: String
    let role = "BUSINESS"
    let legalName: String
    let contactName: String
    let contactPhone: String
    let consentVersion: Int
    var phoneToken: String? = nil
}

struct RegisterResponse: Decodable { let user: User; let access: String; let refresh: String }

struct User: Decodable {
    let id: String
    let phone: String
    let role: String
    let isVerified: Bool
    // Required (the server always sends them; backend test_required_flags_contract): a default here would skip a
    // step, so a missing one is an error, never false.
    /// An admin reset the password: the user must choose a new one before anything else.
    let mustChangePassword: Bool
    /// The account must accept the current consent (18+ and the privacy policy) before anything else.
    let consentRequired: Bool
    /// The number was confirmed with a code sent by SMS.
    let phoneVerified: Bool
}

// MARK: - Jobs

struct TrackRecord: Decodable, Hashable { let label: String }

struct Job: Decodable, Identifiable, Hashable {
    let id: String
    let title: String
    let description: String
    let businessName: String
    let businessTrackRecord: TrackRecord?
    let locationCity: String
    let locationAddress: String
    let workDate: String
    let startTime: String
    let endTime: String
    let numWorkersNeeded: Int
    let requiredSkills: String
    let wageAmount: Int
    let wageCurrency: String
    let wageBasis: String
    /// "250 ILS / يوم" as the server formats it.
    let wageDisplay: String?
    let attendanceRequirements: String
    let cancellationPolicy: String?
    let additionalConditions: String?
    let isNew: Bool?
    let status: String
    let isFunded: Bool
    /// Bumped on every edit; publishing on behalf sends the version the admin confirmed.
    let version: Int?
    /// «هذه الفرصة مدعومة من …» for an opportunity in an open programme (absent otherwise).
    let programmeNote: String?
    /// For its business and the admins: «مدعومة …» or «غير مدعومة: …» with the reason (absent for others).
    var support: JobSupport? = nil
}

struct JobSupport: Decodable, Hashable {
    let supported: Bool
    let text: String
}

struct Page<T: Decodable>: Decodable {
    let count: Int
    let next: String?
    let results: [T]
}

struct ApplyRequest: Encodable { let coverNote: String }
struct ApplicationActionRequest: Encodable { let action: String }

struct JobApplication: Decodable, Identifiable, Hashable {
    let id: String
    let job: String
    let jobTitle: String
    /// Set when the business lists a job's applicants.
    let workerName: String?
    let workerPhone: String?
    let workerIsVerified: Bool?
    let status: String
    let coverNote: String
    let appliedAt: String
    let assignmentId: String?
    let assignmentStatus: String?
}

// MARK: - Worker profile

struct WorkerProfile: Decodable {
    let phone: String
    let isVerified: Bool
    let fullName: String
    let locationCity: String
    let locationRegion: String
    let isAvailable: Bool
}

struct WorkerProfileUpdate: Encodable {
    let fullName: String
    let locationCity: String
    let locationRegion: String
    let isAvailable: Bool
}

// MARK: - Assignments

struct Assignment: Decodable, Identifiable, Hashable {
    let id: String
    let job: String
    let jobTitle: String
    let workerPhone: String
    let businessName: String
    /// E.164, ready for tel: and wa.me links.
    let businessPhone: String?
    let jobWorkDate: String?
    let jobStartTime: String?
    let jobEndTime: String?
    let jobLocationCity: String?
    let jobLocationAddress: String?
    let jobWageAmount: Int?
    let jobWageCurrency: String?
    let jobWageBasis: String?
    let status: String
    /// Set by the server on accept; the terms the wage and any dispute rely on.
    let termsSnapshot: [String: JSONValue]?
    let offeredAt: String?
    let acceptedAt: String?
    let cancellationReason: String?
    let wageObligationId: String?
    /// The wage's status (DUE, AWAITING_ACK, VERIFIED_PAID, …); nil from older servers.
    let wageStatus: String?
    /// On an offer: terms the business changed since the worker applied.
    let changedTerms: [String]?
    /// SUBMITTED / CONFIRMED / DISPUTED, or nil before anyone recorded completion.
    let completionStatus: String?
    /// True when the worker pressed «أتممت يوم عملي واطلب أجري».
    let completionRequestedByWorker: Bool?
    /// A generated day of a placement seat (docs/PLACEMENTS.md); absent while placements are off or from older servers.
    var placementSeatId: Int? = nil
    /// The server's label of the worker's finish button («أتممت يوم عملي» on a placement day).
    var completionLabel: String? = nil
    /// A placement day's state as the seat calendar shows it (UPCOMING, ATTENDED, DONE, RECORDED, VERIFIED, ABSENT, EXCUSED).
    var placements: PlacementDayInfo? = nil
}

/// The `placements` object of a generated day's assignment JSON (docs/PLACEMENTS.md, section 9).
struct PlacementDayInfo: Decodable, Hashable {
    let state: String
    let stateDisplay: String
}

struct Attendance: Decodable, Identifiable, Hashable {
    let id: String
    let submittedByPhone: String
    let workDate: String
    let status: String
}

struct AttendanceSubmit: Encodable { let workDate: String; let notes: String }

struct Completion: Decodable, Hashable {
    let id: String
    let submittedByPhone: String
    let status: String
}

struct CompletionSubmit: Encodable {
    let hoursWorked: String?
    let notes: String
}

struct CancelRequest: Encodable { let reason: String }

// MARK: - Wages

struct WageObligation: Decodable, Identifiable, Hashable {
    let id: String
    let assignment: String
    let jobTitle: String
    let workerPhone: String?
    let workerName: String?
    let businessName: String?
    let businessPhone: String?
    let amount: Int
    let currency: String
    let amountDisplay: String
    let dueDate: String
    let status: String
    /// Newest first.
    let declarations: [PaymentDeclaration]?
    /// A supported day under «الرصيد المحجوز»: Wathb pays the full wage; nothing for the business to do (absent from
    /// an older server).
    var paidByWathb: Bool? = nil
    /// The line to show on a wage Wathb pays, from the server.
    var payerNote: String? = nil
}

struct PaymentDeclaration: Decodable, Hashable {
    let id: String
    let paymentDate: String
    let paymentMethod: String
    let declaredAt: String
    /// True when Jawwal Pay itself confirmed the transfer (automatic mode).
    let providerConfirmed: Bool?
}

/// Body of POST wages/{id}/acknowledge/. `password` only when the phone has no Face ID,
/// Touch ID or passcode; nil is left out of the JSON (device check passed).
struct AcknowledgeRequest: Encodable { let password: String? }

struct DisputePaymentRequest: Encodable {
    let category = "PAYMENT_NOT_RECEIVED"
    let description: String
}

// MARK: - Business

struct JobCreateRequest: Encodable {
    let title: String
    let description: String
    let locationAddress: String
    let locationCity: String
    let workDate: String      // YYYY-MM-DD
    let startTime: String     // HH:MM
    let endTime: String       // HH:MM
    let numWorkersNeeded: Int
    let wageAmount: Int       // agorot
    let wageCurrency = "ILS"
    let wageBasis: String
    /// The sector (from the server's list); omitted, the server takes the business's own.
    var category: String? = nil
}

/// A sector, as the server lists it (jobs/categories/); default: the one the form starts on.
struct Sector: Decodable, Hashable {
    let value: String
    let label: String
    var `default`: Bool? = nil
}

struct BusinessProfile: Decodable {
    let phone: String
    let email: String?
    let legalName: String
    let tradeName: String
    let locationAddress: String
    let locationCity: String
    let contactName: String
    let contactPhone: String
    let verificationStatus: String
    /// E.164; nil or blank when not linked.
    let jawwalPayWallet: String?
}

struct BusinessProfileUpdate: Encodable {
    let legalName: String
    let tradeName: String
    let locationAddress: String
    let locationCity: String
    let contactName: String
    let contactPhone: String
    let jawwalPayWallet: String
}

/// «لم يتم العمل»: category WORKER_NO_SHOW or WORK_INCOMPLETE is required by the server.
struct CompletionDisputeRequest: Encodable { let category: String; let description: String }

/// GET wages/{id}/payment/ — read-only; every value comes from the server.
struct PaymentInfo: Decodable {
    let wageId: String
    let mode: String              // automatic | manual | wathb (paid by Wathb from the reserved balance)
    /// mode wathb: the sentence to show instead of the transfer, from the server.
    var wathbNote: String? = nil
    /// Paying through a provider (a code, a reference, a link): the card the server sends (null until it is on).
    var collect: ServerCard? = nil
    let status: String
    let payable: Bool
    let amount: Int               // agorot
    let amountDisplay: String
    let jobTitle: String
    let workerName: String
    let workerWallet: String
    let businessWallet: String?
    let needsWallet: Bool
    let attempt: PaymentAttempt?
    /// Where the worker receives this wage, frozen at acceptance: "Jawwal Pay", "PalPay", «بنك فلسطين» (absent from an
    /// older server).
    var workerWalletProviderName: String? = nil

    /// The provider to name on the screen; Jawwal Pay when the server does not say.
    var walletProviderName: String {
        guard let name = workerWalletProviderName, !name.isBlank else { return "Jawwal Pay" }
        return name
    }
}

struct PaymentAttempt: Decodable {
    let status: String            // INITIATED | SUCCEEDED | FAILED | UNKNOWN
    let failure: String?
    let resendAvailableAt: String?
}

/// The SMS code, sent once and never kept.
struct PaymentCodeRequest: Encodable { let code: String }

/// Manual mode «حوّلت الأجر». Amount, currency and method are set by the server.
struct DeclarePaymentRequest: Encodable { let transactionReference: String }

// MARK: - Admin

struct AdminBusiness: Decodable, Identifiable, Hashable {
    let id: Int
    let legalName: String
    let tradeName: String?
    let registrationNumber: String?
    let email: String?
    let locationAddress: String?
    let locationCity: String?
    let contactName: String
    let contactPhone: String
    let verificationStatus: String
    let verifiedAt: String?
    let suspensionReason: String?
    /// For institution programmes; set by the admin only.
    let category: String?
    let capacity: Int?
    /// The donor portal may show the business's name.
    let publicNameConsent: Bool?
    /// «محفظة استلام الدعم»: where the Wathb Fund pays the business its daily share (admins only).
    let supportWallet: String?
    let supportWalletProvider: String?
}

/// action: approve / reject / suspend; reason required for the last two.
struct AdminVerifyRequest: Encodable { let action: String; let reason: String }
struct AdminPublishRequest: Encodable { let expectedVersion: Int; let reason: String }

struct AdminWorker: Decodable, Identifiable, Hashable {
    let id: Int
    let phone: String
    let fullName: String
    let isVerified: Bool
    let locationCity: String?
}

struct Dispute: Decodable, Identifiable, Hashable {
    let id: String
    let category: String
    let wageObligation: String?
    let wageObligationStatus: String?
    let disputedDeclaration: String?
    let raisedByPhone: String
    let description: String
    let status: String
    let createdAt: String
    let resolutionNotes: String?

    /// A dispute on a wage the admin can still settle with «الدفع تم» / «الدفع لم يتم».
    var canSettleWage: Bool {
        ["OPEN", "IN_REVIEW"].contains(status) && wageObligation != nil &&
            wageObligationStatus == "DISPUTED" && disputedDeclaration != nil
    }
}

struct ResolutionNotes: Encodable { let resolutionNotes: String }
struct VerifyDeclarationRequest: Encodable { let action: String; let reviewNotes: String }
struct PhoneResolveRequest: Encodable { let action: String; let notes: String }

// MARK: - Reports and blocks

/// A worker reports a job (`job`); a business reports an applicant (`application`, `block`). Nils are left out.
struct ReportRequest: Encodable {
    let job: String?
    let application: String?
    let reason: String
    let note: String
    let block: Bool?
}

struct ReportResponse: Decodable {
    let id: String
    let blocked: Bool  // required (contract test): never a silent "not blocked"
    /// «وصل بلاغك، وسيراجعه فريق وَثْب.»
    let detail: String?
}

/// One row of «المحظورون»: the business or worker I blocked.
struct BlockRow: Decodable, Identifiable, Hashable {
    let id: String
    let name: String?
    let role: String
    let createdAt: String
}

struct BlockJobRequest: Encodable { let job: String }

struct ReportPerson: Decodable, Hashable {
    let role: String?
    let phone: String?
    let name: String?
}

struct ReportJob: Decodable, Hashable {
    let id: String
    let title: String
    let status: String?
    let statusDisplay: String?
}

/// A row of the admin's «البلاغات».
struct AdminReport: Decodable, Identifiable, Hashable {
    let id: String
    let status: String
    let statusDisplay: String?
    let reason: String
    let reasonDisplay: String?
    let note: String?
    /// JOB or WORKER
    let targetType: String
    let blocked: Bool  // required (contract test)
    let isTest: Bool?
    let createdAt: String
    let reporter: ReportPerson?
    let target: ReportPerson?
    let job: ReportJob?
    let resolutionAction: String?
    let resolutionNote: String?
    let resolvedAt: String?
}

struct ReportResolveRequest: Encodable { let action: String; let note: String }

// MARK: - Support payments (programmes)

/// One row of «دفعات الدعم»: a weekly payment an institution recorded for this business.
struct SupportPayment: Decodable, Identifiable, Hashable {
    let id: String
    let institution: String
    let programme: String?
    let weekNumber: Int
    let weekStart: String
    let weekEnd: String
    let verifiedDays: Int?
    /// agorot
    let amount: Int
    let amountDisplay: String
    let reference: String?
    /// PENDING / CONFIRMED / NOT_RECEIVED
    let status: String
    let statusDisplay: String
    let recordedAt: String?
    let respondedAt: String?
}

/// One day of the Wathb fund's daily support for this business (programmes/daily-support/).
struct DailySupportDay: Decodable, Identifiable, Hashable {
    struct Programme: Decodable, Hashable { let id: Int; let name: String }
    let id: String
    let paymentId: Int?
    let date: String
    let programme: Programme
    let workers: Int
    /// agorot
    let amount: Int
    let amountDisplay: String
    /// PAID / READY / WAITING / HELD
    let state: String
    let stateDisplay: String
    let paidAt: String?
    /// Masked: «••••1234».
    let reference: String?
    /// PENDING / CONFIRMED / NOT_RECEIVED once paid.
    let status: String?
    let statusDisplay: String?
    let respondedAt: String?
    let canRespond: Bool
    /// Who pays: «دعم يومي من {المؤسسة}، يدفعه وَثْب» or «دعم يومي من صندوق وَثْب»; absent from an older server.
    var sourceDisplay: String? = nil

    var title: String {
        guard let s = sourceDisplay, !s.isBlank else { return "دعم يومي من صندوق وَثْب" }
        return s
    }
}

// MARK: - Notifications

struct AppNotification: Decodable, Identifiable, Hashable {
    let id: String
    let notificationType: String?
    let title: String
    let body: String
    let relatedModel: String?
    let relatedId: String?
    let isRead: Bool
    let createdAt: String
}

// MARK: - App config

struct AppConfig: Decodable {
    let supportWhatsapp: String?
    /// true on the demo service only (wathb.onrender.com).
    let demoMode: Bool?
    /// Phone codes by SMS: code at registration, «نسيت كلمة السر؟», «تأكيد رقمي» (absent from an older server).
    let smsOtpEnabled: Bool?
    /// Required (contract test): a missing one must not skip the phone verification.
    let phoneVerificationRequired: Bool
    /// «محفظة استلام الأجر» in the worker's account (absent from an older server: hidden).
    var wageWalletChoiceEnabled: Bool? = nil
    /// The iPhone app's forced update: a lower build (CFBundleVersion) shows only «يجب تحديث التطبيق». 0: off.
    /// Required (contract test): a missing one must not skip the forced update.
    let iosMinSupportedBuild: Int
    /// The update button's link; empty or absent: the screen shows only the text.
    var iosAppStoreUrl: String? = nil
    /// «وَثْب يدفع عنكم» offered in the admin's programme form.
    var wathbPaysEnabled: Bool? = nil
    /// «فرص العمل الممتدة» exist on this server; the rules' `placements` object is what the app reads.
    var placementsEnabled: Bool? = nil
}

struct Empty: Decodable {}

// MARK: - Loose JSON (terms_snapshot)

enum JSONValue: Decodable, Hashable {
    case string(String), number(Double), bool(Bool), null
    case array([JSONValue]), object([String: JSONValue])

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let v = try? c.decode(Bool.self) { self = .bool(v) }
        else if let v = try? c.decode(Double.self) { self = .number(v) }
        else if let v = try? c.decode(String.self) { self = .string(v) }
        else if let v = try? c.decode([JSONValue].self) { self = .array(v) }
        else { self = .object(try c.decode([String: JSONValue].self)) }
    }

    var string: String? { if case .string(let s) = self { return s } else { return nil } }
    var int: Int? { if case .number(let n) = self { return Int(n) } else { return nil } }
}

/// The body of a request that sends none.
struct NoBody: Encodable {}

// MARK: - «إرسال إشعار» (admin)

struct AnnouncementRequest: Encodable {
    let title: String
    let body: String
    /// TESTERS / WORKERS / BUSINESSES / ALL / PHONES
    let audience: String
    let phones: [String]
    let preview: Bool
}

struct AnnouncementPreview: Decodable {
    let recipients: Int
    let unknownPhones: [String]
}

struct AnnouncementSent: Decodable {
    let sent: Int
    let unknownPhones: [String]
}

struct AnnouncementRecord: Decodable, Identifiable {
    let id: String
    let sentAt: String
    let title: String
    let body: String
    let audience: String
    let recipients: Int
}
