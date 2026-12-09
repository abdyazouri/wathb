import Combine
import SwiftUI

/// «المتابعة دون تأكيد الرقم» at registration (same rule on Android): never when the server requires a confirmed
/// number; otherwise only after a code failed to send, or after two minutes without a right code.
enum SkipVerification {
    static let after: TimeInterval = 120

    static func allowed(required: Bool, sendFailed: Bool, elapsed: TimeInterval) -> Bool {
        !required && (sendFailed || elapsed >= after)
    }
}

/// Entering a code sent by SMS: the field fills from the message (one-time code), «تأكيد», and «إعادة إرسال الرمز»
/// after a 60-second countdown. The first code is sent when the step opens.
struct CodeEntryView: View {
    let phone: String
    let send: () async throws -> CodeSent
    let verify: (String) async throws -> Void
    var verifyTitle = "تأكيد"
    /// Registration only: «المتابعة دون تأكيد الرقم», offered by SkipVerification's rule.
    var onSkip: (() -> Void)? = nil

    @State private var code = ""
    @State private var info: String?
    @State private var error: String?
    @State private var verifying = false
    @State private var sending = false
    @State private var remaining = 0
    @State private var sentOnce = false
    @State private var sendFailed = false
    @State private var openedAt = Date()
    @State private var now = Date()
    private let tick = Timer.publish(every: 1, on: .main, in: .common).autoconnect()

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(info ?? "نرسل رمزًا من ستة أرقام إلى \(phone.localPhone)…")
                .font(.wathb(15)).foregroundStyle(Brand.muted)
            VStack(alignment: .leading, spacing: 6) {
                Text("الرمز").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
                TextField("", text: $code)
                    .font(.wathb(24, .bold))
                    .multilineTextAlignment(.center)
                    .keyboardType(.numberPad)
                    .textContentType(.oneTimeCode)
                    .environment(\.layoutDirection, .leftToRight)
                    .fieldBox()
                    .onChange(of: code) { _, new in
                        let digits = String(new.asciiDigits.prefix(6))
                        if digits != new { code = digits }
                    }
                    .accessibilityLabel("رمز التحقق")
            }
            FieldError(text: error)
            LoadingButton(title: verifyTitle, loading: verifying) { check() }
                .disabled(code.count != 6 || sending)
            Button { Task { await sendCode() } } label: {
                if sending {
                    ProgressView().frame(maxWidth: .infinity)
                } else if remaining > 0 {
                    Text("إعادة إرسال الرمز بعد \(remaining.arabic) ثانية").frame(maxWidth: .infinity)
                } else {
                    Text("إعادة إرسال الرمز").frame(maxWidth: .infinity)
                }
            }
            .font(.wathb(15, .medium))
            .foregroundStyle(remaining > 0 ? Brand.muted : Brand.primary)
            .disabled(remaining > 0 || sending || verifying)
            .padding(.vertical, 6)
            if let onSkip, SkipVerification.allowed(required: Session.shared.phoneVerificationRequired,
                                                    sendFailed: sendFailed, elapsed: now.timeIntervalSince(openedAt)) {
                Button("المتابعة دون تأكيد الرقم", action: onSkip)
                    .font(.wathb(14)).foregroundStyle(Brand.muted)
                    .frame(maxWidth: .infinity)
            }
        }
        .task {
            guard !sentOnce else { return }
            sentOnce = true
            await sendCode()
        }
        .onReceive(tick) { date in
            now = date
            if remaining > 0 { remaining -= 1 }
        }
    }

    private func sendCode() async {
        sending = true
        error = nil
        defer { sending = false }
        do {
            let sent = try await send()
            info = sent.detail
            remaining = sent.resendAfter ?? 60
            code = ""
        } catch let e as APIError {
            error = e.message
            sendFailed = true
            // A send that certainly failed has no retry_after: ask again at once.
            if let wait = e.field("retry_after") as? Int { remaining = min(wait, 3600) }
        } catch {
            self.error = error.localizedDescription
            sendFailed = true
        }
    }

    private func check() {
        verifying = true
        error = nil
        Task {
            defer { verifying = false }
            do { try await verify(code) }
            catch { self.error = error.localizedDescription; code = "" }
        }
    }
}

/// A code step in a sheet (registration, «تأكيد رقمي»).
struct PhoneCodeSheet: View {
    let title: String
    let phone: String
    let send: () async throws -> CodeSent
    let verify: (String) async throws -> Void
    var onSkip: (() -> Void)? = nil
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                CodeEntryView(phone: phone, send: send, verify: { code in
                    try await verify(code)
                    dismiss()
                }, onSkip: onSkip.map { skip in { dismiss(); skip() } })
                .padding(24)
            }
            .background(Brand.background)
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.medium, .large])
        .interactiveDismissDisabled()
    }
}

/// «نسيت كلمة السر؟»: phone, then the code, then the new password twice, then back to login with a message.
struct ForgotPasswordView: View {
    let onDone: () -> Void

    private enum Stage { case phone, code, password }
    @State private var stage = Stage.phone
    @State private var phone = ""
    @State private var token = ""
    @State private var password = ""
    @State private var again = ""
    @State private var error: String?
    @State private var saving = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                switch stage {
                case .phone:
                    Text("اكتب رقم هاتفك المسجّل، ونرسل إليه رمزًا في رسالة نصية.")
                        .font(.wathb(15)).foregroundStyle(Brand.muted)
                    FormField(label: "رقم الهاتف", text: $phone, keyboard: .phonePad, contentType: .username)
                    FieldError(text: error)
                    LoadingButton(title: "إرسال الرمز", loading: false) {
                        error = phone.isBlank ? "اكتب رقم الهاتف." : nil
                        if error == nil { stage = .code }
                    }
                case .code:
                    CodeEntryView(phone: phone.trimmed,
                                  send: { try await API.sendCode(phone: phone.trimmed, purpose: CodePurpose.resetPassword) },
                                  verify: { code in
                                      token = try await API.verifyCode(phone: phone.trimmed,
                                                                       purpose: CodePurpose.resetPassword, code: code)
                                      stage = .password
                                  })
                    Button("رقم آخر") { error = nil; stage = .phone }
                        .font(.wathb(15)).foregroundStyle(Brand.primary).frame(maxWidth: .infinity)
                case .password:
                    Text("اختر كلمة مرور جديدة.").font(.wathb(15)).foregroundStyle(Brand.muted)
                    PasswordField(label: "كلمة المرور الجديدة", text: $password, contentType: .newPassword)
                    PasswordField(label: "أعد كتابتها", text: $again, contentType: .newPassword)
                    FieldError(text: error)
                    LoadingButton(title: "حفظ كلمة المرور", loading: saving) { save() }
                        .disabled(password.isEmpty || again.isEmpty)
                }
            }
            .padding(24)
        }
        .scrollDismissesKeyboard(.interactively)
        .background(Brand.background)
        .navigationTitle("نسيت كلمة السر")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func save() {
        guard password == again else { error = "كلمتا المرور غير متطابقتين."; return }
        saving = true
        error = nil
        Task {
            defer { saving = false }
            do {
                try await API.resetPassword(phone: phone.trimmed, phoneToken: token, newPassword: password)
                Session.shared.notice = "تم تغيير كلمة المرور. سجّل الدخول بها."
                onDone()
            } catch let e as APIError where (e.field("error") as? String) == "token" {
                error = e.message
                token = ""
                stage = .code
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}

/// «تأكيد رقمي» on «حسابي» for a worker or business: a mark when the number is confirmed.
struct PhoneVerificationRow: View {
    @Binding var toast: String?
    @State private var verified: Bool?
    @State private var phone = ""
    @State private var confirming: PhoneToConfirm?

    var body: some View {
        // A VStack, not a Group: the .task must run while nothing is shown yet.
        VStack(alignment: .leading) {
            if verified == true {
                Label("رقم مؤكَّد", systemImage: "checkmark.seal.fill")
                    .font(.wathb(15, .medium)).foregroundStyle(Brand.primary)
            } else if verified == false {
                Button { confirming = PhoneToConfirm(phone: phone) } label: {
                    Label("تأكيد رقمي", systemImage: "checkmark.message")
                }
                .buttonStyle(OutlineButtonStyle(color: Brand.primary))
            }
        }
        .task { await load() }
        .sheet(item: $confirming) { target in
            PhoneCodeSheet(title: "تأكيد رقمي", phone: target.phone, send: { try await API.sendMyCode() },
                           verify: { code in
                               let user = try await API.verifyMyCode(code)
                               verified = user.phoneVerified ?? true
                               toast = "تأكّد رقمك"
                           })
        }
    }

    private func load() async {
        guard let me = try? await API.me() else { return }
        phone = me.phone
        verified = me.phoneVerified ?? false
    }
}
