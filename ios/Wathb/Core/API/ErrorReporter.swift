import Foundation

/// An answer the app could not read is reported to the server (POST app/errors/): the code the user sees, the endpoint
/// and key path, the platform and the app version. No personal data (no account, no answer content). Once per code
/// per app run; the server rate-limits and deletes them after 30 days. The admin finds them in «أخطاء قراءة الردود».
enum ErrorReporter {
    private static let sent = Locked<Set<String>>([])

    static func report(code: String, detail: String, endpoint: String) {
        guard sent.mutate({ $0.insert(code).inserted }) else { return }
        let info = Bundle.main.infoDictionary ?? [:]
        let version = "\(info["CFBundleShortVersionString"] as? String ?? "?") (\(info["CFBundleVersion"] as? String ?? "?"))"
        let body: [String: String] = ["code": code, "path": detail, "endpoint": endpoint, "platform": "ios",
                                      "app_version": version]
        var request = URLRequest(url: APIClient.baseURL.appendingPathComponent("app/errors/"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        request.timeoutInterval = 15
        Task.detached(priority: .background) { _ = try? await URLSession.shared.data(for: request) }
    }
}

/// A value guarded by a lock (the reporter is called from the API actor and elsewhere).
final class Locked<Value>: @unchecked Sendable {
    private var value: Value
    private let lock = NSLock()
    init(_ value: Value) { self.value = value }
    func mutate<T>(_ body: (inout Value) -> T) -> T {
        lock.lock(); defer { lock.unlock() }
        return body(&value)
    }
}
