import Foundation

/// An Arabic message ready for the screen. `status` is the HTTP code (nil: no answer).
struct APIError: Error, LocalizedError {
    let message: String
    var status: Int? = nil
    /// The raw error body, for screens that read extra keys (e.g. «تحويل الأجر»).
    var body: Data? = nil
    /// Why an answer could not be read (the endpoint and exact key path): under the message on admin screens and in
    /// Debug builds; a short code otherwise.
    var detail: String? = nil
    var errorDescription: String? { Self.text(message, detail: detail, role: TokenStore.role) }

    /// An unreadable amount, ID or state shows the error, never a default. The key path is shown on admin screens and
    /// in Debug builds; workers and businesses see a short code they can send us (the log has the path under it).
    static func text(_ message: String, detail: String?, role: String?, debug: Bool = isDebugBuild) -> String {
        guard let detail else { return message }
        if role == "ADMIN" || debug { return "\(message)\n\(detail)" }
        return "\(message)\nرمز الخطأ: \(code(detail))"
    }

    /// "I-3F9A2C": the same detail always gives the same code (FNV-1a), so a code a user sends matches the log.
    static func code(_ detail: String) -> String {
        var hash: UInt32 = 2_166_136_261
        for byte in detail.utf8 { hash = (hash ^ UInt32(byte)) &* 16_777_619 }
        return "I-" + String(format: "%06X", hash & 0xFFFFFF)
    }

    static var isDebugBuild: Bool {
        #if DEBUG
        return true
        #else
        return false
        #endif
    }

    /// A key of the JSON error body (`failure`, `retry_after`, `needs_wallet`, …).
    func field(_ key: String) -> Any? {
        guard let body, let json = try? JSONSerialization.jsonObject(with: body) as? [String: Any] else { return nil }
        return json[key].flatMap { $0 is NSNull ? nil : $0 }
    }

    static let noConnection = APIError(message: "تعذّر الاتصال بالخادم. تحقّق من الإنترنت ثم حاول مرة أخرى.")
}

/// Talks to the Wathb API (same server and contract as the Android app).
/// Adds the access token, refreshes it once on a 401, and signs out only when
/// the server itself refused the refresh token.
actor APIClient {
    static let shared = APIClient()

    static let baseURL: URL = {
        let s = Bundle.main.object(forInfoDictionaryKey: "ApiBaseUrl") as? String
        return URL(string: s ?? "https://wathb-api2.onrender.com/api/v1/")!
    }()

    private let session: URLSession = {
        let c = URLSessionConfiguration.default
        #if DEMO
        c.timeoutIntervalForRequest = 60  // the free demo server sleeps; its first answer can take about a minute
        #else
        c.timeoutIntervalForRequest = 30
        #endif
        c.waitsForConnectivity = false
        return URLSession(configuration: c)
    }()
    private let decoder: JSONDecoder = {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d
    }()
    private let encoder: JSONEncoder = {
        let e = JSONEncoder(); e.keyEncodingStrategy = .convertToSnakeCase; return e
    }()
    private var refreshTask: Task<Bool, Error>?

    // MARK: Requests

    func get<T: Decodable>(_ path: String, query: [String: String] = [:]) async throws -> T {
        try await send("GET", path, query: query, body: NoBody?.none)
    }

    func post<T: Decodable, B: Encodable>(_ path: String, _ body: B) async throws -> T {
        try await send("POST", path, body: body)
    }

    func post<T: Decodable>(_ path: String) async throws -> T {
        try await send("POST", path, body: NoBody?.none)
    }

    func patch<T: Decodable, B: Encodable>(_ path: String, _ body: B) async throws -> T {
        try await send("PATCH", path, body: body)
    }

    func patch<T: Decodable>(_ path: String) async throws -> T {
        try await send("PATCH", path, body: NoBody?.none)
    }

    /// DELETE answered 204 (no body).
    /// A file (e.g. a CSV), as the server sent it.
    func data(_ path: String, query: [String: String] = [:]) async throws -> Data {
        try await raw("GET", path, query: query, body: nil)
    }

    func delete(_ path: String) async throws {
        _ = try await raw("DELETE", path, query: [:], body: nil)
    }

    /// For calls whose answer is not needed (204 or ignored body).
    func postIgnoringResult<B: Encodable>(_ path: String, _ body: B, authorized: Bool = true) async throws {
        _ = try await raw("POST", path, query: [:], body: try encoder.encode(body), authorized: authorized)
    }

    private func send<T: Decodable, B: Encodable>(_ method: String, _ path: String,
                                                 query: [String: String] = [:], body: B?) async throws -> T {
        let data = try await raw(method, path, query: query, body: try body.map { try encoder.encode($0) })
        let payload = data.isEmpty ? Data("{}".utf8) : data
        do {
            let (value, repaired) = try TolerantDecoding.decode(T.self, from: payload, using: decoder)
            if !repaired.isEmpty { TolerantDecoding.logRepaired(repaired, path) }
            return value
        } catch let failure as TolerantDecoding.Failure {
            let detail = "\(path): \(failure.detail)"
            TolerantDecoding.logFailure(detail, code: APIError.code(detail))
            ErrorReporter.report(code: APIError.code(detail), detail: detail, endpoint: path)
            TolerantDecoding.logRaw(payload, path: "\(path) \(failure.path)")
            throw APIError(message: "ردّ غير متوقع من الخادم.", detail: detail)
        } catch {
            let detail = "\(path): \(error)"
            TolerantDecoding.logFailure(detail, code: APIError.code(detail))
            ErrorReporter.report(code: APIError.code(detail), detail: detail, endpoint: path)
            TolerantDecoding.logRaw(payload, path: path)
            throw APIError(message: "ردّ غير متوقع من الخادم.", detail: detail)
        }
    }

    private func raw(_ method: String, _ path: String, query: [String: String], body: Data?,
                     authorized: Bool = true, retried: Bool = false) async throws -> Data {
        var components = URLComponents(url: Self.baseURL.appendingPathComponent(path), resolvingAgainstBaseURL: false)!
        if !query.isEmpty { components.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) } }
        var request = URLRequest(url: components.url!)
        request.httpMethod = method
        Self.addStandardHeaders(to: &request)
        if let body {
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let token = authorized ? TokenStore.accessToken : nil
        if let token { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }

        let data: Data, response: URLResponse
        do { (data, response) = try await session.data(for: request) }
        catch let e as URLError where e.code == .timedOut {
            throw APIError(message: "انتهت مهلة الاتصال بالخادم")
        } catch { throw APIError.noConnection }

        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        if code == 401, token != nil, !retried {
            if try await refreshTokens() {
                return try await raw(method, path, query: query, body: body, authorized: authorized, retried: true)
            }
            throw APIError(message: "انتهت الجلسة، سجّل الدخول من جديد.", status: 401)
        }
        guard (200..<300).contains(code) else {
            let error = APIError(message: Self.message(from: data), status: code, body: data)
            // An admin reset the password: the app shows «اختر كلمة مرور جديدة» until it is changed.
            if code == 403, error.field("error") as? String == "password_change_required" {
                await Session.requirePasswordChange()
            }
            // The account has not accepted the current consent: the consent replaces the home screen.
            if code == 403, error.field("error") as? String == "consent_required" {
                await Session.requireConsent()
            }
            throw error
        }
        return data
    }

    /// The app understands placement items (docs/PLACEMENTS_ISOLATION.md): the lists may include them.
    static let placementsHeader = "X-Wathb-Placements"

    /// The headers every request carries (Accept, the language, and the placements header).
    static func addStandardHeaders(to request: inout URLRequest) {
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("ar", forHTTPHeaderField: "Accept-Language")
        request.setValue("1", forHTTPHeaderField: placementsHeader)
    }

    // MARK: Token refresh

    /// One refresh at a time. True: new tokens saved. False: the server refused the
    /// refresh token, so the session is over. Throws when there was no verdict (offline, 5xx).
    private func refreshTokens() async throws -> Bool {
        if let refreshTask { return try await refreshTask.value }
        let task = Task<Bool, Error> {
            guard let refresh = TokenStore.refreshToken else { await Session.expire(); return false }
            var request = URLRequest(url: Self.baseURL.appendingPathComponent("auth/token/refresh/"))
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try encoder.encode(RefreshRequest(refresh: refresh))
            let data: Data, response: URLResponse
            do { (data, response) = try await session.data(for: request) }
            catch { throw APIError.noConnection }
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            if (200..<300).contains(code), let r = try? decoder.decode(RefreshResponse.self, from: data) {
                TokenStore.save(access: r.access, refresh: r.refresh ?? refresh)
                return true
            }
            // Only 400/401 mean the server judged the refresh token and refused it.
            if code == 400 || code == 401 { await Session.expire(); return false }
            throw APIError.noConnection
        }
        refreshTask = task
        defer { refreshTask = nil }
        return try await task.value
    }

    // MARK: Error body → Arabic message

    /// The server sends {"error", "detail", "fields"?}. For a validation error the detail is only
    /// the generic «بعض الحقول غير صالحة.», so the per-field reasons in "fields" win.
    static func message(from data: Data) -> String {
        guard !data.isEmpty, let json = try? JSONSerialization.jsonObject(with: data) else { return "فشل الطلب" }
        guard let dict = json as? [String: Any] else { return messages(json).first ?? "خطأ في الطلب" }
        if let fields = dict["fields"] ?? dict["errors"] {  // "errors": the programme admin API
            var seen = Set<String>(), lines: [String] = []
            for m in messages(fields) where seen.insert(m).inserted { lines.append(m) }
            if !lines.isEmpty { return lines.joined(separator: "\n") }
        }
        if let detail = dict["detail"] as? String { return detail }
        if let nfe = dict["non_field_errors"] { return messages(nfe).first ?? "بيانات غير صالحة" }
        return messages(dict).first ?? "خطأ في الطلب"
    }

    /// First message of each field, in order; nested objects are flattened.
    private static func messages(_ value: Any) -> [String] {
        switch value {
        case let s as String: return [s]
        case let a as [Any]: return a.first.map { messages($0) } ?? []
        case let d as [String: Any]: return d.keys.sorted().flatMap { messages(d[$0]!) }
        default: return []
        }
    }
}
