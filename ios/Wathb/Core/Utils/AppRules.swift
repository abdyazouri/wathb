import Foundation

/// The business rules the app shows (status labels, sectors, wage bases, programme lists, deadlines and the sentences
/// built from them) come from the server: GET app/rules/ (backend yawmiyati/app_rules.py), fetched at launch and kept
/// for the next one. The server's value wins over the one built into the app, which stays only for a first launch
/// with no connection (or an older server): a change of rule reaches every installed app with no new build.
struct AppRulesPayload: Codable, Equatable {
    struct Option: Codable, Hashable { let value: String; let label: String }
    let version: Int
    let labels: [String: [String: String]]
    let lists: [String: [Option]]
    let texts: [String: String]
    /// «فرص العمل الممتدة» (docs/PLACEMENTS.md): sent only while the server's PLACEMENTS_ENABLED is on.
    var placements: PlacementsRules? = nil
}

enum AppRules {
    private static let storageKey = "wathb.app_rules"
    nonisolated(unsafe) private(set) static var current: AppRulesPayload? = stored()

    /// At launch: the latest rules, kept for the next launch. A failure keeps the last copy.
    static func refresh() async {
        guard let fresh: AppRulesPayload = try? await APIClient.shared.get("app/rules/") else { return }
        apply(fresh)
    }

    /// nil forgets the kept copy too (the built-in rules until the next fetch).
    static func apply(_ payload: AppRulesPayload?) {
        current = payload
        if let payload, let data = try? JSONEncoder().encode(payload) {
            UserDefaults.standard.set(data, forKey: storageKey)
        } else {
            UserDefaults.standard.removeObject(forKey: storageKey)
        }
    }

    private static func stored() -> AppRulesPayload? {
        guard let data = UserDefaults.standard.data(forKey: storageKey) else { return nil }
        return try? JSONDecoder().decode(AppRulesPayload.self, from: data)
    }

    /// The server's labels of a kind over the built-in ones (a value only the server knows is added).
    static func labels(_ kind: String, _ builtIn: [String: String]) -> [String: String] {
        builtIn.merging(current?.labels[kind] ?? [:]) { _, server in server }
    }

    static func label(_ kind: String, _ value: String?, _ builtIn: [String: String]) -> String {
        value.flatMap { labels(kind, builtIn)[$0] } ?? StatusLabels.unmapped
    }

    /// An ordered list (sectors, wage bases…): the server's when it has one.
    static func options(_ kind: String, _ builtIn: [(String, String)]) -> [(String, String)] {
        guard let list = current?.lists[kind], !list.isEmpty else { return builtIn }
        return list.map { ($0.value, $0.label) }
    }

    static func text(_ key: String, _ builtIn: String) -> String {
        guard let t = current?.texts[key], !t.isEmpty else { return builtIn }
        return t
    }
}
