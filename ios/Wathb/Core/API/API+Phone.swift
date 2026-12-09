import Foundation

/// Phone codes by SMS (backend sms/phone_api.py): registration, «نسيت كلمة السر؟» and «تأكيد رقمي». Shown only when
/// app/config says sms_otp_enabled.
extension API {
    private static var phone: APIClient { .shared }

    /// purpose: REGISTER or RESET_PASSWORD (a reset always answers the same sentence, registered or not).
    static func sendCode(phone number: String, purpose: String) async throws -> CodeSent {
        try await phone.post("auth/phone/send-code/", SendCodeRequest(phone: number, purpose: purpose))
    }

    /// The right code gives a phone_token (15 minutes, single use).
    static func verifyCode(phone number: String, purpose: String, code: String) async throws -> String {
        let r: PhoneTokenResponse = try await phone.post("auth/phone/verify/",
                                                         VerifyCodeRequest(phone: number, purpose: purpose, code: code))
        return r.phoneToken
    }

    static func sendMyCode() async throws -> CodeSent { try await phone.post("auth/phone/me/send-code/") }

    static func verifyMyCode(_ code: String) async throws -> User {
        try await phone.post("auth/phone/me/verify/", MyCodeRequest(code: code))
    }

    static func resetPassword(phone number: String, phoneToken: String, newPassword: String) async throws {
        try await phone.postIgnoringResult("auth/password/reset/",
                                           ResetPasswordRequest(phone: number, phoneToken: phoneToken,
                                                                newPassword: newPassword), authorized: false)
    }
}

enum CodePurpose {
    static let register = "REGISTER"
    static let resetPassword = "RESET_PASSWORD"
}

struct CodeSent: Decodable {
    let detail: String
    let resendAfter: Int?
}

struct SendCodeRequest: Encodable { let phone: String; let purpose: String }
struct VerifyCodeRequest: Encodable { let phone: String; let purpose: String; let code: String }
struct MyCodeRequest: Encodable { let code: String }
struct PhoneTokenResponse: Decodable { let phoneToken: String }
struct ResetPasswordRequest: Encodable { let phone: String; let phoneToken: String; let newPassword: String }
