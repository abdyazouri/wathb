import SwiftUI

/// Arabic labels for «المؤسسات والبرامج» (server values → what the admin reads).
enum ProgrammeLabels {
    /// The active sectors, from the server (app/rules/, the admin's list in «القطاعات»): never written here.
    static var categories: [(String, String)] { AppRules.options("category", []) }
    static var kinds: [(String, String)] { AppRules.options("institution_kind", [
        ("ASSOCIATION", "جمعية"), ("NGO", "منظمة غير حكومية"), ("INTERNATIONAL", "منظمة دولية"),
        ("WATHB_FUND", "صندوق وَثْب"), ("OTHER", "أخرى"),
    ]) }
    static var roles: [(String, String)] { AppRules.options("member_role", [
        ("MANAGER", "مدير البرنامج"), ("ME", "المتابعة والتقييم"), ("FINANCE", "المالية"),
    ]) }
    static var fundingPaths: [(String, String)] { AppRules.options("funding_path", [
        ("FUND", "صندوق وَثْب"), ("INSTITUTION_INDIRECT", "المؤسسة، من تمويل مانح"),
        ("INSTITUTION_DIRECT", "المؤسسة، من ميزانيتها"),
    ]) }

    /// Any sector's name, a stopped one too (old records keep showing it).
    static func category(_ v: String) -> String {
        AppRules.labels("category", [:])[v] ?? (v.isEmpty ? "—" : v)
    }

    /// «البناء · من ١ يناير ٢٠٢٧ إلى ٢٨ يناير ٢٠٢٧»: start first whatever the bidi run, and no category when there is none.
    static func span(category: String, start: String, end: String) -> String {
        let dates = "من \(ArabicFormat.date(start)) إلى \(ArabicFormat.date(end))"
        return category.isEmpty ? dates : "\(self.category(category)) · \(dates)"
    }
    static func kind(_ v: String) -> String { label(kinds, v) }
    static func role(_ v: String) -> String { label(roles, v) }
    static func fundingPath(_ v: String) -> String { label(fundingPaths, v) }

    static var payers: [(String, String)] { AppRules.options("payer", [("INSTITUTION", "المؤسسة تدفع بنفسها"), ("WATHB", "وَثْب يدفع عنكم")]) }
    static func payer(_ v: String) -> String { label(payers, v) }

    /// The stage the API computes from the dates, or CANCELLED once cancelled before its start.
    static func stage(_ v: String) -> String {
        AppRules.labels("programme_stage", ["BEFORE_START": "قبل البدء", "RUNNING": "جارٍ", "ENDED": "منتهٍ",
                                            "CANCELLED": "أُلغي"])[v] ?? v
    }

    static func stageColor(_ v: String) -> Color {
        switch v {
        case "RUNNING": return Brand.primary
        case "ENDED": return Brand.muted
        case "CANCELLED": return Brand.error
        default: return Brand.amber
        }
    }

    private static func label(_ list: [(String, String)], _ v: String) -> String {
        list.first { $0.0 == v }?.1 ?? (v.isEmpty ? "—" : v)
    }
}

/// Amounts typed in shekels, sent in agorot (the API's unit).
enum Shekels {
    /// "40", "٤٠", "12.5", "١٢٫٥٠", "1,000" → agorot; nil when it is not an amount (or has more than 2 decimals).
    static func agorot(_ text: String) -> Int? {
        var s = ""
        for c in text.trimmingCharacters(in: .whitespaces) {
            if let d = c.wholeNumberValue, c.isNumber { s.append(String(d)) }
            else if c == "." || c == "٫" { s.append(".") }
            else if c == "," || c == "٬" || c == " " { continue }
            else { return nil }
        }
        guard !s.isEmpty, s.filter({ $0 == "." }).count <= 1 else { return nil }
        let parts = s.split(separator: ".", omittingEmptySubsequences: false)
        guard let whole = Int(parts[0].isEmpty ? "0" : parts[0]) else { return nil }
        var minor = 0
        if parts.count == 2 {
            let frac = parts[1]
            guard frac.count <= 2, frac.isEmpty || Int(frac) != nil else { return nil }
            minor = Int(frac.padding(toLength: 2, withPad: "0", startingAt: 0)) ?? 0
        }
        let (result, overflow) = whole.multipliedReportingOverflow(by: 100)
        return overflow ? nil : result + minor
    }

    /// agorot → "40" or "12.50", for editing.
    static func text(_ agorot: Int) -> String {
        agorot % 100 == 0 ? String(agorot / 100) : String(format: "%d.%02d", agorot / 100, agorot % 100)
    }
}

/// yyyy-MM-dd in the Gregorian calendar (the API's dates).
enum APIDate {
    private static let formatter: DateFormatter = {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    static func string(_ date: Date) -> String { formatter.string(from: date) }
    static func date(_ string: String) -> Date? { formatter.date(from: String(string.prefix(10))) }
}
