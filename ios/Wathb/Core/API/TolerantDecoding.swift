import Foundation
import os

/// A missing, null or new field never breaks a whole screen, but a default is never invented where it could mislead:
/// - a display-only text (DisplayOnly: a label, title, name, note, description, message, reason, address…) that is
///   missing, null or of another JSON type reads "" and the decode is tried again; new fields are ignored as before;
/// - anything else (money amounts, IDs, states, flags and dates that drive a button or an action, counts, lists,
///   whole objects) is never defaulted: the screen shows «ردّ غير متوقع من الخادم.» with the exact key path
///   (a worker never sees a wage of 0 ₪ because a field changed).
/// What was repaired is logged in Debug builds, and the raw answer when nothing can be read.
enum TolerantDecoding {
    private static let log = Logger(subsystem: "com.wathb.app", category: "decoding")

    struct Failure: Error {
        let path: String
        let reason: String
        var detail: String { "\(reason): \(path)" }
    }

    /// The value, and the paths that got a default.
    static func decode<T: Decodable>(_ type: T.Type, from data: Data, using decoder: JSONDecoder) throws -> (T, [String]) {
        do { return (try decoder.decode(T.self, from: data), []) } catch let first as DecodingError {
            guard var json = try? JSONSerialization.jsonObject(with: data, options: [.fragmentsAllowed]) else {
                throw failure(first)
            }
            var repaired: [String] = []
            var last = first
            for _ in 0..<60 {
                guard let (path, value, adding) = repair(last),
                      let next = set(json, path[...], value, adding: adding) else { break }
                json = next
                if repaired.last != describe(path) { repaired.append(describe(path)) }
                guard let body = try? JSONSerialization.data(withJSONObject: json, options: [.fragmentsAllowed]) else { break }
                do { return (try decoder.decode(T.self, from: body), repaired) }
                catch let e as DecodingError { last = e }
            }
            throw failure(last)
        }
    }

    static func failure(_ error: DecodingError) -> Failure {
        switch error {
        case .keyNotFound(let key, let c): return Failure(path: describe(c.codingPath + [key]), reason: "حقل ناقص")
        case .valueNotFound(_, let c): return Failure(path: describe(c.codingPath), reason: "قيمة فارغة")
        case .typeMismatch(let t, let c): return Failure(path: describe(c.codingPath), reason: "نوع غير متوقع (\(t))")
        case .dataCorrupted(let c): return Failure(path: describe(c.codingPath), reason: "قيمة غير صالحة")
        @unknown default: return Failure(path: "$", reason: "\(error)")
        }
    }

    static func describe(_ path: [CodingKey]) -> String {
        path.reduce("$") { s, key in key.intValue.map { "\(s)[\($0)]" } ?? "\(s).\(key.stringValue)" }
    }

    static func logRaw(_ data: Data, path: String) {
        #if DEBUG
        let text = String(decoding: data.prefix(4000), as: UTF8.self)
        log.error("Undecodable answer at \(path, privacy: .public): \(text, privacy: .public)")
        #endif
    }

    /// Every build: the code a user may send us, with the endpoint and key path it stands for (no personal data).
    static func logFailure(_ detail: String, code: String) {
        log.error("Unreadable answer \(code, privacy: .public): \(detail, privacy: .public)")
    }

    static func logRepaired(_ paths: [String], _ endpoint: String) {
        #if DEBUG
        log.notice("Defaults put in \(endpoint, privacy: .public): \(paths.joined(separator: ", "), privacy: .public)")
        #endif
    }

    // MARK: Repair

    /// (where, what, whether the last key is added under the decoder's own name).
    private static func repair(_ error: DecodingError) -> ([CodingKey], Any, Bool)? {
        // Only display-only texts are repaired; everything else fails with its path.
        let last: CodingKey?
        switch error {
        case .keyNotFound(let key, _): last = key
        case .valueNotFound(_, let c), .typeMismatch(_, let c): last = c.codingPath.last
        default: last = nil
        }
        guard let name = last?.stringValue, DisplayOnly.allows(name) else { return nil }
        switch error {
        // A missing key: null first, then valueNotFound tells its type. Added under the decoder's name for it, even
        // when the wire has a key the decoder cannot map (e.g. "last_24h" read as "last24H").
        case .keyNotFound(let key, let c): return (c.codingPath + [key], NSNull(), true)
        case .valueNotFound(let t, let c): return c.codingPath.isEmpty || !(t is String.Type) ? nil : (c.codingPath, "", false)
        case .typeMismatch(let t, let c): return c.codingPath.isEmpty || !(t is String.Type) ? nil : (c.codingPath, "", false)
        default: return nil
        }
    }

    /// The JSON with `value` at `path` (a missing key is added under the decoder's own name for it).
    private static func set(_ node: Any, _ path: ArraySlice<CodingKey>, _ value: Any, adding: Bool) -> Any? {
        guard let key = path.first else { return value }
        if let index = key.intValue {
            guard var array = node as? [Any], array.indices.contains(index) else { return nil }
            guard let child = set(array[index], path.dropFirst(), value, adding: adding) else { return nil }
            array[index] = child
            return array
        }
        guard var dict = node as? [String: Any] else { return nil }
        let name = adding && path.count == 1 ? key.stringValue : jsonKey(for: key.stringValue, in: dict)
        if path.count == 1 {
            dict[name] = value
            return dict
        }
        guard let existing = dict[name], let child = set(existing, path.dropFirst(), value, adding: adding) else { return nil }
        dict[name] = child
        return dict
    }

    /// The JSON key the decoder reads as `codingKey` (snake_case on the wire); the coding key itself when absent.
    private static func jsonKey(for codingKey: String, in dict: [String: Any]) -> String {
        if dict[codingKey] != nil { return codingKey }
        let wanted = codingKey.replacingOccurrences(of: "_", with: "").lowercased()
        return dict.keys.first { $0.replacingOccurrences(of: "_", with: "").lowercased() == wanted } ?? codingKey
    }
}

/// The fields that may read "" when the server leaves them out, sends null or another type: texts only shown, never
/// money, IDs, states, flags, dates, counts or lists. By the key's ending (the decoder's camelCase name).
enum DisplayOnly {
    static let endings = ["display", "label", "title", "name", "note", "notes", "description", "text", "message",
                          "reason", "detail", "subtitle", "hint", "city", "address", "comment", "error", "problem",
                          "sender"]

    /// Never, even shown as text: money (an amount shown empty would mislead as much as 0 ₪).
    static let money = ["amount", "wage", "share", "fee", "total", "balance", "price", "cost", "credit", "money",
                        "paid", "due", "refund", "budget"]

    static func allows(_ key: String) -> Bool {
        let k = key.lowercased()
        return endings.contains { k.hasSuffix($0) } && !money.contains { k.contains($0) }
    }
}
