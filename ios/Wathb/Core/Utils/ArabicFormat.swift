import Foundation

// Same output as android ui/utils/ArabicFormat.kt.

extension String {
    /// "250" → "٢٥٠"
    var arabicDigits: String {
        String(map { c -> Character in
            guard let d = c.wholeNumberValue, c.isASCII else { return c }
            return Character(UnicodeScalar(0x0660 + d)!)
        })
    }

    /// "٤٨٢ 913" → "482913": Arabic keyboards type Arabic-Indic digits.
    var asciiDigits: String {
        String(compactMap { c -> Character? in
            guard let d = c.wholeNumberValue else { return nil }
            return Character(String(d))
        })
    }

    /// "250 ILS" from the server → "٢٥٠ ₪"
    var arabicAmount: String { replacingOccurrences(of: "ILS", with: "₪").arabicDigits }

    /// A value kept exactly as typed inside an Arabic sentence (a transaction number, a wallet's last digits): Latin
    /// digits, left to right, isolated from the text around it (U+2066 … U+2069), so "TEST-1001" never becomes «١٠٠١-TEST».
    var ltrIsolated: String { isEmpty ? self : "\u{2066}\(self)\u{2069}" }

    /// "+970599123456" → "0599123456" (how people type and read Palestinian mobiles).
    var localPhone: String {
        for prefix in ["+970", "+972"] where hasPrefix(prefix) { return "0" + dropFirst(prefix.count) }
        return self
    }
}

extension Int {
    var arabic: String { String(self).arabicDigits }

    /// The app's one money formatter from agorot: "١,١٢٠ ₪", "١,٢٥٠.٥٠ ₪", "٨٠ ₪". Thousands are separated, whole amounts
    /// carry no fraction, and the shekel sign is attached with a no-break space so it never wraps alone. The separators
    /// are the plain comma and point: the app's font (Thmanyah Sans) has no glyph for «٬» (U+066C) or «٫» (U+066B), and
    /// the system fallback drew them with a gap («٢ ,٠١٥»); between Arabic-Indic digits the comma sits tight.
    var shekels: String {
        let sign = self < 0 ? "-" : ""
        let abs = Swift.abs(self)
        var major = String(abs / 100)
        var grouped = ""
        while major.count > 3 {
            grouped = "," + major.suffix(3) + grouped
            major = String(major.dropLast(3))
        }
        grouped = major + grouped
        let minor = abs % 100
        let number = minor == 0 ? grouped : grouped + "." + String(format: "%02d", minor)
        return sign + number.arabicDigits + "\u{00A0}₪"
    }

    /// Agorot rounded to the nearest whole shekel, then `shekels`: "١٬٧٣٣ ₪" for an estimate.
    var wholeShekels: String { ((self + 50) / 100 * 100).shekels }
}

enum ArabicFormat {
    private static let months = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
                                 "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]

    /// Gaza's clock: the one calendar the app's dates are read in, whatever the phone or the server wrote.
    static let gaza = TimeZone(identifier: "Asia/Gaza")!

    /// "YYYY-MM-DD" of an ISO value, as a Gaza date: a plain date is kept as it is; a datetime with an offset
    /// ("2026-12-31T22:37:00Z", "2027-01-01T00:37:00+02:00") is moved to Gaza time first, so a decision taken at 00:37
    /// on 1 January never reads as 31 December. A datetime without an offset is read by its own date.
    static func gazaDate(_ iso: String) -> String {
        guard iso.count > 10, iso.contains("T") else { return String(iso.prefix(10)) }
        let parser = ISO8601DateFormatter()
        parser.formatOptions = [.withInternetDateTime]
        var moment = parser.date(from: iso)
        if moment == nil {
            parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            moment = parser.date(from: iso)
        }
        guard let moment else { return String(iso.prefix(10)) }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = gaza
        let c = calendar.dateComponents([.year, .month, .day], from: moment)
        return String(format: "%04d-%02d-%02d", c.year ?? 0, c.month ?? 0, c.day ?? 0)
    }

    /// "YYYY-MM-DD" or a full ISO datetime → "١٦ أكتوبر ٢٠٢٦" (the Gaza date, see `gazaDate`)
    static func date(_ iso: String?) -> String {
        guard let iso else { return "" }
        let parts = gazaDate(iso).split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3, (1...12).contains(parts[1]) else { return iso }
        return "\(parts[2].arabic) \(months[parts[1] - 1]) \(parts[0].arabic)"
    }

    /// "٣ يناير": a day and its month, for a line that already says the year is this one.
    static func dayMonth(_ iso: String) -> String {
        let parts = gazaDate(iso).split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3, (1...12).contains(parts[1]) else { return date(iso) }
        return "\(parts[2].arabic) \(months[parts[1] - 1])"
    }

    /// 12-hour clock: "07:00:00" → "٧:٠٠ صباحًا", "13:30" → "١:٣٠ مساءً", "00:15" → "١٢:١٥ صباحًا".
    static func time(_ iso: String?) -> String {
        guard let iso else { return "" }
        let parts = iso.prefix(5).split(separator: ":").compactMap { Int($0) }
        guard parts.count == 2 else { return String(iso.prefix(5)).arabicDigits }
        let (h, m) = (parts[0], parts[1])
        let hour12 = h % 12 == 0 ? 12 : h % 12
        return "\(hour12.arabic):\(String(format: "%02d", m).arabicDigits) \(h < 12 ? "صباحًا" : "مساءً")"
    }

    /// wage_amount (agorot) → "٢٥٠ ₪ / يوم"
    static func wage(_ minor: Int, currency: String, basis: String) -> String {
        let sym = currency == "ILS" ? "₪" : currency
        let basisAr = AppRules.labels("wage_basis_unit", ["PER_DAY": "/ يوم", "PER_HOUR": "/ ساعة", "PER_TASK": "/ مهمة"])[basis] ?? ""
        return "\((minor / 100).arabic) \(sym) \(basisAr)".trimmingCharacters(in: .whitespaces)
    }

    static func basisWord(_ basis: String?) -> String {
        guard let basis else { return "" }
        return AppRules.labels("wage_basis_word", ["PER_DAY": "يومي", "PER_HOUR": "بالساعة", "PER_TASK": "بالمهمة"])[basis] ?? basis
    }

    static func paymentMethod(_ method: String?) -> String {
        guard let method else { return "" }
        return AppRules.labels("payment_method", ["JAWWAL_PAY": "جوال باي", "PALPAY": "بال باي",
                                                  "BANK_OF_PALESTINE": "بنك فلسطين"])[method] ?? method
    }
}
