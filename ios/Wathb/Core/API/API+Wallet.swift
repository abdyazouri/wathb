import Foundation

/// «محفظة استلام الأجر» (backend accounts/wage_wallet_api.py). Shown only when app/config says
/// wage_wallet_choice_enabled; the server refuses changes otherwise.
extension API {
    private static var wallet: APIClient { .shared }

    static func wageWallet() async throws -> WageWallet { try await wallet.get("workers/wage-wallet/") }

    /// A code to the worker's registered number (purpose WAGE_WALLET).
    static func sendWageWalletCode() async throws -> CodeSent { try await wallet.post("workers/wage-wallet/send-code/") }

    static func changeWageWallet(_ r: WageWalletChange) async throws -> WageWallet {
        try await wallet.post("workers/wage-wallet/", r)
    }

    /// Admin «المطابقة الأسبوعية»: week is any day of it (YYYY-MM-DD).
    static func reconciliation(week: String) async throws -> ReconciliationReport {
        try await wallet.get("admin/reconciliation/", query: ["week": week])
    }

    static func reconciliationFile(week: String) async throws -> Data {
        try await wallet.data("admin/reconciliation/export/", query: ["week": week])
    }

    /// Admin «العمال» ← «محفظة الأجر»: the worker's accepted assignments not declared paid yet.
    static func payableAssignments(worker: Int) async throws -> [PayableAssignment] {
        try await wallet.get("admin/workers/\(worker)/payable-assignments/")
    }

    /// Admin: the wallet frozen on one assignment, before its wage is declared paid.
    static func setPayeeWallet(assignment: String, _ r: PayeeWalletRequest) async throws -> PayeeWalletResult {
        try await wallet.post("admin/assignments/\(assignment)/payee-wallet/", r)
    }
}

struct WalletProviderOption: Decodable, Hashable {
    let value: String
    let name: String
}

struct WageWallet: Decodable, Equatable {
    let enabled: Bool
    let provider: String
    let providerName: String
    let wallet: String
    let usesRegisteredPhone: Bool
    let providers: [WalletProviderOption]
    /// "sms": a code to the registered number; "password": only when codes are off or for a test account.
    let verification: String

    /// «Jawwal Pay: رقمك المسجّل» or «PalPay: 0569123987».
    var summary: String { "\(providerName): \(usesRegisteredPhone ? "رقمك المسجّل" : wallet.localPhone)" }
}

/// wallet "" keeps the registered phone. Exactly one proof; nil is left out of the JSON.
struct WageWalletChange: Encodable, Equatable {
    let provider: String
    let wallet: String
    var code: String? = nil
    var currentPassword: String? = nil

    /// A Palestinian mobile number as the server takes it (accounts.utils.normalize_phone): 059/056XXXXXXX, or the
    /// same after +970, +972 or 00970.
    static func isMobile(_ typed: String) -> Bool {
        let t = typed.trimmed
        let digits = t.asciiDigits
        let nine: Substring
        if t.hasPrefix("+970") || t.hasPrefix("+972") { nine = digits.dropFirst(3) }
        else if digits.hasPrefix("00970") { nine = digits.dropFirst(5) }
        else if digits.hasPrefix("0") { nine = digits.dropFirst(1) }
        else { return false }
        return nine.count == 9 && (nine.hasPrefix("59") || nine.hasPrefix("56"))
    }

    static func make(provider: String, useRegisteredPhone: Bool, typed: String, verification: String,
                     code: String = "", password: String = "") -> WageWalletChange {
        let trimmed = typed.trimmed
        let number = useRegisteredPhone ? "" : (trimmed.hasPrefix("+") ? "+" : "") + trimmed.asciiDigits
        return verification == "sms"
            ? WageWalletChange(provider: provider, wallet: number, code: String(code.asciiDigits.prefix(6)))
            : WageWalletChange(provider: provider, wallet: number, currentPassword: password)
    }
}

struct PayeeWalletRequest: Encodable {
    let provider: String
    let wallet: String
    let note: String
}

struct PayableAssignment: Decodable, Identifiable, Hashable {
    let assignment: String
    let jobTitle: String
    let business: String
    let workDate: String
    let wageStatus: String?
    let workerWallet: String
    let workerWalletProviderName: String
    var id: String { assignment }
}

struct PayeeWalletResult: Decodable {
    let workerWallet: String
    let workerWalletProviderName: String
}
