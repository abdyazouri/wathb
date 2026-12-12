import Foundation
import Observation

/// Which part of the app is showing: the login screens, the Face ID lock, or a role's home.
@MainActor
@Observable
final class Session {
    static let shared = Session()

    enum Screen: Equatable { case login, unlock, home(role: String) }

    var screen: Screen
    /// Shown once on the login screen (e.g. the session expired).
    var notice: String?
    /// WhatsApp support number from app/config/; empty hides the button.
    var supportWhatsapp = ""
    /// The server is the demo service (app config demo_mode): «محاكاة أسبوع (عرض)» appears.
    var demoMode = false
    /// app/config sms_otp_enabled: the code flows (registration, «نسيت كلمة السر؟», «تأكيد رقمي») appear.
    var smsOtpEnabled = false
    /// app/config phone_verification_required: registration needs a confirmed number (no «المتابعة دون تأكيد الرقم»).
    var phoneVerificationRequired = false
    /// app/config wage_wallet_choice_enabled: «محفظة استلام الأجر» appears on a worker's «حسابي».
    var wageWalletChoiceEnabled = false
    /// app/config ios_min_supported_build and ios_app_store_url: this build is too old (UpdateGate).
    var updateRequired = false
    /// app/config wathb_pays_enabled: «من يدفع للمنشآت» in the admin's programme form.
    var wathbPaysEnabled = false
    var appStoreURL: URL?
    /// An admin reset the password: «اختر كلمة مرور جديدة» replaces the home screen until it is done.
    var mustChangePassword = false
    /// The account has not accepted the current consent: it replaces the home screen until accepted.
    var mustAcceptConsent = false
    /// The temporary password typed at login, in memory only, so the user is not asked for it again.
    var temporaryPassword: String?
    /// A one-off message over the home screen (e.g. «تم تغيير كلمة المرور»).
    var homeToast: String?

    private init() {
        TokenStore.clearIfFreshInstall()
        if !TokenStore.isLoggedIn {
            screen = .login
        } else if TokenStore.biometricLogin {
            screen = .unlock
        } else {
            screen = .home(role: TokenStore.role ?? "")
        }
    }

    func signedIn(role: String) { screen = .home(role: role) }

    /// After login: keep the temporary password in memory when the server asks for a new one.
    func signedIn(_ user: User, password: String) {
        if user.mustChangePassword == true {
            temporaryPassword = password
            mustChangePassword = true
        }
        screen = .home(role: user.role)
    }

    /// A saved session (or unlock) may belong to an account an admin has since reset, or one that
    /// has not accepted the current consent.
    func checkPasswordChange() async {
        guard case .home = screen, let me = try? await API.me() else { return }
        if me.mustChangePassword == true { mustChangePassword = true }
        if me.consentRequired == true { mustAcceptConsent = true }
    }

    /// Any API call answered 403 consent_required.
    static func requireConsent() async { shared.mustAcceptConsent = true }

    func consentAccepted() { mustAcceptConsent = false }

    /// Any API call answered 403 password_change_required.
    static func requirePasswordChange() async { shared.mustChangePassword = true }

    func passwordChanged() {
        mustChangePassword = false
        temporaryPassword = nil
        homeToast = "تم تغيير كلمة المرور"
    }

    private func forgetPasswordChange() {
        mustChangePassword = false
        temporaryPassword = nil
        mustAcceptConsent = false
    }

    func unlocked() { screen = .home(role: TokenStore.role ?? "") }

    func logout() async {
        await API.logout()
        forgetPasswordChange()
        screen = .login
    }

    /// The account was deleted; the server already ended the session.
    func accountDeleted() {
        TokenStore.clear()
        forgetPasswordChange()
        screen = .login
    }

    /// The server refused the refresh token.
    static func expire() async {
        TokenStore.clear()
        shared.forgetPasswordChange()
        shared.notice = "انتهت الجلسة، سجّل الدخول من جديد."
        shared.screen = .login
    }

    func loadConfig() async {
        if let config = try? await API.config() {
            supportWhatsapp = config.supportWhatsapp ?? ""
            demoMode = config.demoMode ?? false
            smsOtpEnabled = config.smsOtpEnabled ?? false
            phoneVerificationRequired = config.phoneVerificationRequired ?? false
            wageWalletChoiceEnabled = config.wageWalletChoiceEnabled ?? false
            wathbPaysEnabled = config.wathbPaysEnabled ?? false
            updateRequired = UpdateGate.required(build: UpdateGate.currentBuild, minimum: config.iosMinSupportedBuild)
            appStoreURL = config.iosAppStoreUrl.flatMap { $0.isEmpty ? nil : URL(string: $0) }
        }
    }
}
