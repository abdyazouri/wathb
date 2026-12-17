import Foundation

/// The endpoints the iPhone app uses (paths as in android/data/api/*Api.kt).
enum API {
    fileprivate static var c: APIClient { .shared }

    // MARK: Auth

    static func login(phone: String, password: String) async throws -> User {
        let tokens: TokenPair = try await c.post("auth/login/", LoginRequest(phone: phone, password: password))
        TokenStore.save(access: tokens.access, refresh: tokens.refresh)
        do {
            let user: User = try await c.get("auth/me/")
            TokenStore.role = user.role
            return user
        } catch {
            TokenStore.clear()
            throw APIError(message: "تعذّر تحميل ملف المستخدم")
        }
    }

    static func registerWorker(_ r: RegisterWorkerRequest) async throws -> User {
        let resp: RegisterResponse = try await c.post("auth/register/", r)
        TokenStore.save(access: resp.access, refresh: resp.refresh)
        TokenStore.role = resp.user.role
        return resp.user
    }

    static func registerBusiness(_ r: RegisterBusinessRequest) async throws -> User {
        let resp: RegisterResponse = try await c.post("auth/register/", r)
        TokenStore.save(access: resp.access, refresh: resp.refresh)
        TokenStore.role = resp.user.role
        return resp.user
    }

    /// Blacklists the refresh token on the server (best effort), then wipes the session.
    static func logout() async {
        if let refresh = TokenStore.refreshToken {
            try? await c.postIgnoringResult("auth/logout/", RefreshRequest(refresh: refresh))
        }
        TokenStore.clear()
    }

    static func me() async throws -> User { try await c.get("auth/me/") }

    /// After an admin reset: the temporary password as current, and the user's own new one.
    static func changePassword(current: String, new: String) async throws {
        try await c.postIgnoringResult("auth/change-password/",
                                       ChangePasswordRequest(currentPassword: current, newPassword: new))
    }

    /// A signed-in worker or business accepts the current consent (lifts the server's 403 consent_required).
    static func acceptConsent(version: Int) async throws {
        try await c.postIgnoringResult("auth/consent/", ConsentRequest(consentVersion: version))
    }

    static func deleteAccount(password: String) async throws {
        try await c.postIgnoringResult("auth/delete-account/", PasswordRequest(password: password))
        TokenStore.clear()
    }

    static func config() async throws -> AppConfig {
        try await c.get("app/config/")
    }

    // MARK: Jobs

    static func jobs(page: Int) async throws -> Page<Job> {
        try await c.get("jobs/", query: ["page": String(page)])
    }

    static func job(_ id: String) async throws -> Job { try await c.get("jobs/\(id)/") }

    static func apply(jobId: String, coverNote: String) async throws -> JobApplication {
        try await c.post("jobs/\(jobId)/apply/", ApplyRequest(coverNote: coverNote))
    }

    static func withdraw(jobId: String, applicationId: String) async throws -> JobApplication {
        try await c.patch("jobs/\(jobId)/applications/\(applicationId)/", ApplicationActionRequest(action: "withdraw"))
    }

    // MARK: Worker

    static func myApplications() async throws -> [JobApplication] {
        let page: Page<JobApplication> = try await c.get("workers/applications/")
        return page.results
    }

    static func workerProfile() async throws -> WorkerProfile { try await c.get("workers/profile/") }

    static func updateWorkerProfile(_ u: WorkerProfileUpdate) async throws -> WorkerProfile {
        try await c.patch("workers/profile/", u)
    }

    // MARK: Assignments

    static func assignments() async throws -> [Assignment] {
        let page: Page<Assignment> = try await c.get("assignments/")
        return page.results
    }

    static func assignment(_ id: String) async throws -> Assignment { try await c.get("assignments/\(id)/") }
    static func accept(_ id: String) async throws -> Assignment { try await c.post("assignments/\(id)/accept/") }
    static func decline(_ id: String) async throws -> Assignment { try await c.post("assignments/\(id)/decline/") }

    static func cancel(_ id: String, reason: String) async throws -> Assignment {
        try await c.post("assignments/\(id)/cancel/", CancelRequest(reason: reason))
    }

    static func attendance(_ id: String) async throws -> [Attendance] { try await c.get("assignments/\(id)/attendance/") }

    static func checkIn(_ id: String, workDate: String) async throws -> Attendance {
        try await c.post("assignments/\(id)/attendance/", AttendanceSubmit(workDate: workDate, notes: ""))
    }

    static func confirmAttendance(_ id: String, record: String) async throws -> Attendance {
        try await c.patch("assignments/\(id)/attendance/\(record)/confirm/")
    }

    static func disputeAttendance(_ id: String, record: String) async throws -> Attendance {
        try await c.patch("assignments/\(id)/attendance/\(record)/dispute/")
    }

    /// Nil when nobody recorded completion yet (the server answers 404).
    static func completion(_ id: String) async throws -> Completion? {
        do { return try await c.get("assignments/\(id)/completion/") as Completion }
        catch let e as APIError where e.status == 404 { return nil }
    }

    /// «أتممت يوم عملي واطلب أجري». The server ignores a second press.
    static func requestWage(_ id: String, hoursWorked: String? = nil, notes: String = "") async throws -> Completion {
        try await c.post("assignments/\(id)/completion/", CompletionSubmit(hoursWorked: hoursWorked, notes: notes))
    }

    static func confirmCompletion(_ id: String) async throws -> Completion {
        try await c.patch("assignments/\(id)/completion/confirm/")
    }

    static func disputeCompletion(_ id: String) async throws -> Completion {
        try await c.patch("assignments/\(id)/completion/dispute/", [String: String]())
    }

    // MARK: Wages

    static func wages() async throws -> [WageObligation] {
        let page: Page<WageObligation> = try await c.get("wages/")
        return page.results
    }

    /// Call only after Face ID / passcode passed, or with the account password.
    static func acknowledge(_ wageId: String, password: String?) async throws -> WageObligation {
        try await c.post("wages/\(wageId)/acknowledge/", AcknowledgeRequest(password: password))
    }

    static func disputePayment(_ wageId: String, description: String) async throws -> WageObligation {
        try await c.post("wages/\(wageId)/dispute-payment/", DisputePaymentRequest(description: description))
    }

    // MARK: Notifications

    static func notifications() async throws -> [AppNotification] {
        let page: Page<AppNotification> = try await c.get("notifications/")
        return page.results
    }

    static func markRead(_ id: String) async throws -> AppNotification { try await c.patch("notifications/\(id)/read/") }
    static func markAllRead() async throws { try await c.postIgnoringResult("notifications/read-all/", NoBody()) }
}

// MARK: - Admin

extension API {

    static func adminBusinesses(status: String?) async throws -> [AdminBusiness] {
        let page: Page<AdminBusiness> = try await c.get("admin/businesses/",
                                                       query: status.map { ["verification_status": $0] } ?? [:])
        return page.results
    }

    static func verifyBusiness(_ id: Int, action: String, reason: String) async throws -> AdminBusiness {
        try await c.patch("admin/businesses/\(id)/verify/", AdminVerifyRequest(action: action, reason: reason))
    }

    /// Every business's jobs, newest first; `statuses` empty means all.
    static func adminJobs(statuses: [String], page: Int) async throws -> Page<Job> {
        var query = ["page": String(page)]
        if !statuses.isEmpty { query["status"] = statuses.joined(separator: ",") }
        return try await c.get("jobs/", query: query)
    }

    /// Every job of one business (drafts included), newest first.
    static func adminBusinessJobs(_ businessId: Int) async throws -> [Job] {
        try await c.get("admin/businesses/\(businessId)/jobs/")
    }

    /// A draft created on behalf of the business; the server audits it and notifies the business.
    static func adminCreateJob(_ businessId: Int, _ r: JobCreateRequest) async throws -> Job {
        try await c.post("admin/businesses/\(businessId)/jobs/", r)
    }

    /// Publishes only the version the admin confirmed (409 if the terms changed since).
    static func adminPublishJob(_ jobId: String, version: Int, reason: String) async throws -> Job {
        try await c.post("admin/jobs/\(jobId)/publish/", AdminPublishRequest(expectedVersion: version, reason: reason))
    }

    /// The sectors with their Arabic labels; for an admin acting for a business, its id marks that business's default.
    static func sectors(business: Int? = nil) async throws -> [Sector] {
        try await c.get("jobs/categories/", query: business.map { ["business": String($0)] } ?? [:])
    }

    /// The applicants of a business's opportunity, as the business sees them (admin acting on its behalf).
    static func adminApplicants(jobId: String) async throws -> [JobApplication] {
        let page: Page<JobApplication> = try await c.get("admin/jobs/\(jobId)/applications/")
        return page.results
    }

    /// action: offer / reject, on the business's behalf (same rules; audited; the business is told).
    static func adminApplicationAction(jobId: String, applicationId: String, action: String) async throws -> JobApplication {
        try await c.patch("admin/jobs/\(jobId)/applications/\(applicationId)/", ApplicationActionRequest(action: action))
    }

    /// Ends the user's sessions and returns a temporary password, shown to the admin once.
    static func resetBusinessPassword(_ businessId: Int) async throws -> String {
        let r: TemporaryPasswordResponse = try await c.post("admin/businesses/\(businessId)/reset-password/")
        return r.temporaryPassword
    }

    static func resetWorkerPassword(_ workerId: Int) async throws -> String {
        let r: TemporaryPasswordResponse = try await c.post("admin/workers/\(workerId)/reset-password/")
        return r.temporaryPassword
    }

    static func adminWorkers(verified: Bool?, search: String) async throws -> [AdminWorker] {
        var query: [String: String] = [:]
        if let verified { query["is_verified"] = verified ? "true" : "false" }
        if !search.isBlank { query["search"] = search.trimmed }
        let page: Page<AdminWorker> = try await c.get("admin/workers/", query: query)
        return page.results
    }

    /// action: verify / suspend
    static func verifyWorker(_ id: Int, action: String) async throws -> AdminWorker {
        try await c.patch("admin/workers/\(id)/verify/", ["action": action])
    }

    static func wageDisputes() async throws -> [Dispute] {
        let page: Page<Dispute> = try await c.get("disputes/", query: ["category": "WAGE_DISPUTED"])
        return page.results
    }

    static func resolveDispute(_ id: String, notes: String) async throws -> Dispute {
        try await c.post("admin/disputes/\(id)/resolve/", ResolutionNotes(resolutionNotes: notes))
    }

    /// «الدفع تم» (verify) / «الدفع لم يتم» (reject); the server also resolves the dispute.
    static func settleWage(_ dispute: Dispute, action: String, notes: String) async throws {
        guard let wage = dispute.wageObligation, let declaration = dispute.disputedDeclaration else { return }
        try await c.postIgnoringResult("wages/\(wage)/declarations/\(declaration)/verify/",
                                       VerifyDeclarationRequest(action: action, reviewNotes: notes))
    }

    /// Wages awaiting the worker's acknowledgement for days: the admin calls the worker.
    static func staleWages() async throws -> [WageObligation] { try await c.get("admin/disputes/stale-wages/") }

    /// Wages due 3+ days with no payment declared: the admin calls the business.
    static func unpaidWages() async throws -> [WageObligation] { try await c.get("admin/disputes/unpaid-wages/") }

    /// action: confirmed_by_phone / disputed_by_phone
    static func phoneResolveWage(_ id: String, action: String, notes: String) async throws -> WageObligation {
        try await c.patch("wages/\(id)/admin-phone-resolve/", PhoneResolveRequest(action: action, notes: notes))
    }
}

// MARK: - Business

extension API {
    /// A business sees its own jobs (every status).
    static func myJobs(page: Int) async throws -> Page<Job> {
        try await c.get("jobs/", query: ["page": String(page)])
    }

    /// A new job is a draft on the server; this submits and publishes it.
    static func publish(_ jobId: String) async throws -> Job {
        let _: Job = try await c.post("jobs/\(jobId)/submit/")
        return try await c.post("jobs/\(jobId)/publish/")
    }

    static func cancelJob(_ jobId: String, reason: String) async throws -> Job {
        try await c.post("jobs/\(jobId)/cancel/", CancelRequest(reason: reason))
    }

    /// A new draft with the same terms.
    static func cloneJob(_ jobId: String) async throws -> Job { try await c.post("jobs/\(jobId)/clone/") }

    static func applicants(jobId: String) async throws -> [JobApplication] {
        let page: Page<JobApplication> = try await c.get("jobs/\(jobId)/applications/")
        return page.results
    }

    /// action: offer / reject
    static func applicationAction(jobId: String, applicationId: String, action: String) async throws -> JobApplication {
        try await c.patch("jobs/\(jobId)/applications/\(applicationId)/", ApplicationActionRequest(action: action))
    }

    /// Confirms the work; the wage becomes due and the app opens «تحويل الأجر».
    static func businessComplete(_ id: String) async throws -> Assignment {
        try await c.post("assignments/\(id)/business-complete/")
    }

    /// «لم يتم العمل»: opens a dispute for the admin.
    static func reportNotDone(_ id: String, category: String, notes: String) async throws -> Completion {
        try await c.patch("assignments/\(id)/completion/dispute/", CompletionDisputeRequest(category: category, description: notes))
    }

    static func businessProfile() async throws -> BusinessProfile { try await c.get("businesses/profile/") }

    static func updateBusinessProfile(_ u: BusinessProfileUpdate) async throws -> BusinessProfile {
        try await c.patch("businesses/profile/", u)
    }

    // «تحويل الأجر»

    static func payment(_ wageId: String) async throws -> PaymentInfo { try await c.get("wages/\(wageId)/payment/") }

    /// Jawwal Pay sends the business an SMS code.
    static func initiatePayment(_ wageId: String) async throws -> PaymentInfo {
        try await c.post("wages/\(wageId)/payment/initiate/")
    }

    /// Relays the code once.
    static func confirmPayment(_ wageId: String, code: String) async throws -> PaymentInfo {
        try await c.post("wages/\(wageId)/payment/confirm/", PaymentCodeRequest(code: code))
    }

    /// Manual mode «حوّلت الأجر».
    static func declarePayment(_ wageId: String, reference: String) async throws {
        try await c.postIgnoringResult("wages/\(wageId)/declare-payment/", DeclarePaymentRequest(transactionReference: reference))
    }
}

// MARK: - Reports and blocks (android ModerationApi.kt)

extension API {
    /// «إبلاغ عن هذه الفرصة» (worker).
    static func reportJob(_ jobId: String, reason: String, note: String) async throws -> ReportResponse {
        try await c.post("moderation/reports/", ReportRequest(job: jobId, application: nil, reason: reason,
                                                              note: note.trimmed, block: nil))
    }

    /// «إبلاغ عن هذا العامل» (business); `block` is «لا أريد طلبات من هذا العامل».
    static func reportApplicant(_ applicationId: String, reason: String, note: String, block: Bool) async throws -> ReportResponse {
        try await c.post("moderation/reports/", ReportRequest(job: nil, application: applicationId, reason: reason,
                                                              note: note.trimmed, block: block))
    }

    /// «المحظورون»: the businesses (worker) or workers (business) I blocked.
    static func blocks() async throws -> [BlockRow] { try await c.get("moderation/blocks/") }

    /// A worker blocks the business of this job (201 new, 200 already blocked).
    static func blockJobBusiness(_ jobId: String) async throws -> BlockRow {
        try await c.post("moderation/blocks/", BlockJobRequest(job: jobId))
    }

    static func unblock(_ blockId: String) async throws { try await c.delete("moderation/blocks/\(blockId)/") }

    /// «البلاغات»: open reports first; `openOnly` shows only the open ones.
    static func adminReports(openOnly: Bool) async throws -> [AdminReport] {
        try await c.get("admin/reports/", query: openOnly ? ["status": "OPEN"] : [:])
    }

    /// action: dismiss / cancel_job / suspend_business / deactivate_worker
    static func resolveReport(_ id: String, action: String, note: String) async throws -> AdminReport {
        try await c.post("admin/reports/\(id)/resolve/", ReportResolveRequest(action: action, note: note.trimmed))
    }

    /// «إرسال إشعار»: with `preview` only counts the recipients; otherwise sends.
    static func previewAnnouncement(_ r: AnnouncementRequest) async throws -> AnnouncementPreview {
        try await c.post("admin/announcements/", r)
    }

    static func sendAnnouncement(_ r: AnnouncementRequest) async throws -> AnnouncementSent {
        try await c.post("admin/announcements/", r)
    }

    static func announcements() async throws -> [AnnouncementRecord] { try await c.get("admin/announcements/") }
}

// MARK: - Support payments (programmes)

extension API {
    /// «دفعات الدعم»: the payments institutions recorded for this business.
    static func supportPayments() async throws -> [SupportPayment] { try await c.get("programmes/support-payments/") }

    /// «تأكيد الاستلام» (409 once answered).
    static func confirmSupportPayment(_ id: String) async throws -> SupportPayment {
        try await c.post("programmes/support-payments/\(id)/confirm/")
    }

    /// «لم أستلمها» (409 once answered).
    /// The Wathb fund's daily support, newest first.
    static func dailySupport() async throws -> [DailySupportDay] { try await c.get("programmes/daily-support/") }

    static func confirmDailySupport(_ paymentId: Int) async throws -> DailySupportDay {
        try await c.post("programmes/daily-support/\(paymentId)/confirm/")
    }

    static func dailySupportNotReceived(_ paymentId: Int) async throws -> DailySupportDay {
        try await c.post("programmes/daily-support/\(paymentId)/not-received/")
    }

    static func supportPaymentNotReceived(_ id: String) async throws -> SupportPayment {
        try await c.post("programmes/support-payments/\(id)/not-received/")
    }
}
