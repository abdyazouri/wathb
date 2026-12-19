import Foundation

/// «الأجور المستحقة» with Jawwal Pay's transfer code (backend wages/payments/collect.py, the action "jawwal_ussd";
/// android ReserveAdmin): by business, a button per worker that opens the dialer with the code, a business's workers one
/// after another (one USSD call each), and the admin's record after each, since the app cannot see the outcome.
enum PayoutDial {
    static let via = "jawwal_ussd"
    static let referenceLabel = "رقم التحويل من رسالة Jawwal Pay (اختياري)"
    static let markNote = "لا يعرف التطبيق نتيجة الاتصال: سجّل التحويل إن نجح. يبقى تأكيد العامل هو الإثبات."
    static let queueDone = "انتهت أجور هذه المنشأة. ما لم تسجّله يبقى في القائمة."

    struct Group: Identifiable, Hashable {
        let business: NamedRef
        let rows: [ReservePayout]
        var id: Int { business.id }
    }

    /// The provider buttons the server offered on one payout, the dial action apart.
    static func providerActions(_ p: ReservePayout) -> [ServerAction] { (p.actions ?? []).filter { $0.code == nil } }

    /// Jawwal Pay's transfer code for this payout, when the server offers it (its url is nil on the demo).
    static func dialAction(_ p: ReservePayout) -> ServerAction? {
        p.status == "QUEUED" ? (p.actions ?? []).first { $0.code != nil } : nil
    }

    /// By business, in the server's order (the oldest due first).
    static func groups(_ rows: [ReservePayout]) -> [Group] {
        var order: [Int] = []
        var byBusiness: [Int: [ReservePayout]] = [:]
        for row in rows {
            if byBusiness[row.business.id] == nil { order.append(row.business.id) }
            byBusiness[row.business.id, default: []].append(row)
        }
        return order.map { Group(business: byBusiness[$0]![0].business, rows: byBusiness[$0]!) }
    }

    /// The payouts of a business to go through one after another: those the server sends a code for.
    static func queue(_ group: Group) -> [Int] { group.rows.filter { dialAction($0) != nil }.map(\.id) }

    /// From `from` on, the first payout in `queue` still waiting for its transfer; queue.count when none is left.
    static func next(_ queue: [Int], from: Int, rows: [ReservePayout]) -> Int {
        guard from < queue.count else { return queue.count }
        return (from..<queue.count).first { i in rows.first { $0.id == queue[i] }.flatMap(dialAction) != nil } ?? queue.count
    }

    static func workersLine(_ group: Group) -> String { "أيام العمل: \(group.rows.count.arabic)" }
    static func queueButton(_ count: Int) -> String { "حوّل لعمّالها واحدًا بعد الآخر (\(count.arabic))" }
    static func progress(_ position: Int, _ count: Int) -> String { "العامل \((position + 1).arabic) من \(count.arabic)" }

    /// The dialer's URL for a server link: a tel: one with # as %23 (a raw # starts a fragment and is dropped), * kept.
    /// nil for no link (the demo sends none) or one the app does not open.
    static func url(_ link: String?) -> URL? {
        guard let link = link?.trimmingCharacters(in: .whitespaces), !link.isEmpty else { return nil }
        if link.lowercased().hasPrefix("tel:") {
            return URL(string: "tel:" + link.dropFirst(4).replacingOccurrences(of: "#", with: "%23"))
        }
        return link.lowercased().hasPrefix("https://") ? URL(string: link) : nil
    }

    /// Shown left to right inside an Arabic line: a code of digits, * and # has no letters to set its direction.
    static func ltr(_ text: String) -> String { "\u{2066}\(text)\u{2069}" }
}
