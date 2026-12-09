import SwiftUI

// Same consent text and version as backend accounts/consent.py and android ConsentScreen.kt (the server records the version).
let consentVersion = 2

let privacyPolicyURL = URL(string: "https://wathb.quotefather.com/privacy")!

private let consentText = """
شروط الاستخدام وسياسة الخصوصية — وَثْب

باستخدامك لتطبيق وَثْب، فإنك توافق على ما يلي:

١. جمع البيانات
نجمع رقم هاتفك وبيانات ملفك الشخصي وسجل عملك على المنصة.

٢. استخدام البيانات
تُستخدم بياناتك لمطابقتك بأصحاب العمل، وإدارة المدفوعات، وتحسين الخدمة، وضمان سلامة المنصة.

٣. حماية بياناتك
لا نبيع بياناتك ولا نشاركها مع أطراف خارجية لأغراض تجارية.
حاضنتنا Tech for Palestine تطّلع، عبر لوحة متابعة للقراءة فقط، على أسماء المنشآت والعمال، وعناوين فرص العمل، وحالة العمل والأجور، دون أرقام الهواتف أو الهويات أو بيانات المحافظ أو أرقام العمليات أو نصوص الاعتراضات.

٤. حقوقك
يحق لك حذف حسابك وبياناتك في أي وقت من «حسابي ← حذف حسابي» في التطبيق، أو بالتواصل مع الدعم.

٥. التعديلات
قد نُحدِّث هذه الشروط ونُخطرك بأي تغييرات جوهرية.

بالمتابعة، تؤكد أنك قرأت هذه الشروط وتوافق عليها.
"""

/// The consent: before registering, or for a signed-in account that has not accepted the current
/// version (`forExistingAccount`: «موافقة ومتابعة» records it, «تسجيل الخروج» leaves). Needs the 18+ box.
struct ConsentView: View {
    var forExistingAccount = false
    let onAccepted: (Int) -> Void
    @State private var checked = false
    @State private var busy = false
    @State private var toast: String?

    var body: some View {
        VStack(spacing: 16) {
            if forExistingAccount {
                Text("حدّثنا الشروط وسياسة الخصوصية. اقرأها ووافق عليها لتتابع استخدام وَثْب.")
                    .font(.wathb(15)).foregroundStyle(Brand.muted).frame(maxWidth: .infinity, alignment: .leading)
            }
            ScrollView {
                Text(consentText).font(.wathb(15)).frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 8)
            }
            HStack(alignment: .top) {
                Button { checked.toggle() } label: {
                    Image(systemName: checked ? "checkmark.square.fill" : "square").font(.title3)
                        .foregroundStyle(checked ? Brand.primary : .primary)
                        .frame(minWidth: 44, minHeight: 44)
                }
                .accessibilityLabel("أؤكد أن عمري 18 سنة فأكثر، وأوافق على سياسة الخصوصية")
                // «سياسة الخصوصية» opens the policy on the website (same address as privacyPolicyURL).
                Text("أؤكد أن عمري 18 سنة فأكثر، وأوافق على [سياسة الخصوصية](https://wathb.quotefather.com/privacy)")
                    .font(.wathb(15)).tint(Brand.primary)
                Spacer()
            }
            Button(forExistingAccount ? "موافقة ومتابعة" : "أكمل التسجيل") { accept() }
                .buttonStyle(PrimaryButtonStyle())
                .disabled(!checked || busy)
            if forExistingAccount {
                Button("تسجيل الخروج") { Task { await Session.shared.logout() } }
                    .font(.wathb(15)).foregroundStyle(Brand.primary)
                    .disabled(busy)
            }
        }
        .padding(24)
        .background(Brand.background)
        .navigationTitle(forExistingAccount ? "تحديث الشروط وسياسة الخصوصية" : "الشروط والأحكام")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
    }

    private func accept() {
        guard forExistingAccount else { onAccepted(consentVersion); return }
        busy = true
        Task {
            defer { busy = false }
            do {
                try await API.acceptConsent(version: consentVersion)
                Session.shared.consentAccepted()
                onAccepted(consentVersion)
            } catch {
                toast = error.localizedDescription
            }
        }
    }
}

struct RegisterView: View {
    let consentVersion: Int
    let onLogin: () -> Void

    @State private var role = "WORKER"
    @State private var phone = ""
    @State private var password = ""
    @State private var fullName = ""
    @State private var legalName = ""
    @State private var contactName = ""
    @State private var contactPhone = ""
    @State private var loading = false
    @State private var toast: String?
    /// «تأكيد الرقم» (sms_otp_enabled): the token for the phone it was given for.
    @State private var phoneToken: (phone: String, token: String)?
    /// The number being confirmed (the sheet carries it, so it is the one typed when «تسجيل» was tapped).
    @State private var confirmingPhone: PhoneToConfirm?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("نوع الحساب").font(.wathb(16, .medium))
                Picker("نوع الحساب", selection: $role) {
                    Text("عامل").tag("WORKER")
                    Text("منشأة").tag("BUSINESS")
                }
                .pickerStyle(.segmented)

                FormField(label: "رقم الهاتف", text: $phone, keyboard: .phonePad, contentType: .username)
                PasswordField(text: $password, contentType: .newPassword)
                if role == "WORKER" {
                    FormField(label: "الاسم الكامل", text: $fullName, contentType: .name)
                } else {
                    FormField(label: "الاسم التجاري الرسمي", text: $legalName, contentType: .organizationName)
                    FormField(label: "اسم جهة الاتصال", text: $contactName, contentType: .name)
                    FormField(label: "هاتف جهة الاتصال", text: $contactPhone, keyboard: .phonePad, contentType: .telephoneNumber)
                }
                LoadingButton(title: "تسجيل", loading: loading, action: register).padding(.top, 8)
                Button("لديك حساب بالفعل؟ سجّل الدخول", action: onLogin)
                    .font(.wathb(15)).foregroundStyle(Brand.primary)
                    .frame(maxWidth: .infinity)
            }
            .padding(24)
        }
        .scrollDismissesKeyboard(.interactively)
        .background(Brand.background)
        .navigationTitle("إنشاء حساب")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
        .sheet(item: $confirmingPhone) { target in
            let number = target.phone
            PhoneCodeSheet(title: "تأكيد رقم الهاتف", phone: number,
                           send: { try await API.sendCode(phone: number, purpose: CodePurpose.register) },
                           verify: { code in
                               let token = try await API.verifyCode(phone: number, purpose: CodePurpose.register, code: code)
                               phoneToken = (number, token)
                               submit()
                           },
                           onSkip: { submit() })
        }
    }

    /// With sms_otp_enabled the phone is confirmed with a code first; otherwise as before.
    private func register() {
        let worker = role == "WORKER"
        let missing = phone.isBlank || password.isBlank ||
            (worker ? fullName.isBlank : legalName.isBlank || contactName.isBlank || contactPhone.isBlank)
        guard !missing else { toast = "يرجى ملء جميع الحقول المطلوبة"; return }
        if Session.shared.smsOtpEnabled && phoneToken?.phone != phone.trimmed {
            confirmingPhone = PhoneToConfirm(phone: phone.trimmed)
            return
        }
        submit()
    }

    private func submit() {
        let worker = role == "WORKER"
        let token = phoneToken?.phone == phone.trimmed ? phoneToken?.token : nil
        loading = true
        Task {
            defer { loading = false }
            do {
                let user = worker
                    ? try await API.registerWorker(.init(phone: phone.trimmed, password: password,
                                                         fullName: fullName.trimmed, consentVersion: consentVersion,
                                                         phoneToken: token))
                    : try await API.registerBusiness(.init(phone: phone.trimmed, password: password,
                                                           legalName: legalName.trimmed, contactName: contactName.trimmed,
                                                           contactPhone: contactPhone.trimmed, consentVersion: consentVersion,
                                                           phoneToken: token))
                Session.shared.signedIn(role: user.role)
            } catch let e as APIError where e.field("phone_token") != nil {
                phoneToken = nil  // expired or used: confirm the number again
                toast = e.message
            } catch {
                toast = error.localizedDescription
            }
        }
    }
}

struct PhoneToConfirm: Identifiable {
    let phone: String
    var id: String { phone }
}

/// Shown on launch when the user turned on Face ID login. The saved session is used only
/// after the check passes; the only other way in is signing in again with the password.
struct UnlockView: View {
    @State private var error: String?
    private let available = Biometrics.isAvailable

    var body: some View {
        VStack(spacing: 20) {
            Spacer()
            Text("وَثْب").font(.wathb(44, .black)).foregroundStyle(Brand.primary)
            if available {
                Image(systemName: Biometrics.systemImage).font(.system(size: 64)).foregroundStyle(Brand.primary)
                Text("افتح التطبيق بـ\(Biometrics.name)").font(.wathb(17, .medium)).multilineTextAlignment(.center)
                if let error { Text(error).font(.wathb(14)).foregroundStyle(Brand.error).multilineTextAlignment(.center) }
                Button("الدخول بـ\(Biometrics.name)") { Task { await unlock() } }
                    .buttonStyle(PrimaryButtonStyle())
            } else {
                Text("لا يوجد Face ID ولا رمز قفل على الهاتف الآن، فادخل بكلمة المرور.")
                    .font(.wathb(16)).multilineTextAlignment(.center)
            }
            Button("الدخول بكلمة المرور") {
                // Leave the saved session entirely; the password login starts a new one.
                Task { await Session.shared.logout() }
            }
            .font(.wathb(15)).foregroundStyle(Brand.primary)
            Spacer()
        }
        .padding(24)
        .background(Brand.background)
        .task { if available { await unlock() } }
    }

    private func unlock() async {
        error = nil
        if let message = await Biometrics.authenticate(reason: "الدخول إلى وَثْب") {
            error = message
        } else {
            Session.shared.unlocked()
        }
    }
}
