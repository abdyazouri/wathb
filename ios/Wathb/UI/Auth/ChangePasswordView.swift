import SwiftUI

/// «اختر كلمة مرور جديدة» after an admin reset. It replaces the home screen and cannot be skipped;
/// signing out is the only way out. The temporary password typed at login is reused from memory.
struct ChangePasswordView: View {
    @State private var session = Session.shared
    @State private var current = ""
    @State private var new = ""
    @State private var confirm = ""
    @State private var busy = false
    @State private var currentError: String?
    @State private var newError: String?
    @State private var error: String?

    /// Asked only when the app no longer has the temporary password (e.g. after a restart).
    private var needsCurrent: Bool { session.temporaryPassword == nil }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Image(systemName: "lock.rotation").font(.system(size: 44)).foregroundStyle(Brand.primary)
                        .frame(maxWidth: .infinity)
                    Text("أعطاك فريق وَثْب كلمة مرور مؤقتة. اختر كلمة مرور جديدة خاصة بك لتكمل.")
                        .font(.wathb(16)).fixedSize(horizontal: false, vertical: true)

                    if needsCurrent {
                        PasswordField(label: "كلمة المرور المؤقتة", text: $current)
                        fieldError(currentError)
                    }
                    PasswordField(label: "كلمة المرور الجديدة", text: $new, contentType: .newPassword)
                    PasswordField(label: "تأكيد كلمة المرور الجديدة", text: $confirm, contentType: .newPassword)
                    fieldError(newError)
                    Text("٨ أحرف على الأقل، ولا تكون أرقامًا فقط ولا كلمة شائعة.")
                        .font(.wathb(13)).foregroundStyle(Brand.muted)
                    if let error { Text(error).font(.wathb(14)).foregroundStyle(Brand.error) }

                    LoadingButton(title: "حفظ كلمة المرور", loading: busy, action: submit).padding(.top, 8)
                    Button("تسجيل الخروج") { Task { await session.logout() } }
                        .font(.wathb(15)).foregroundStyle(Brand.primary)
                        .frame(maxWidth: .infinity)
                        .disabled(busy)
                }
                .padding(20)
            }
            .scrollDismissesKeyboard(.interactively)
            .background(Brand.background)
            .navigationTitle("اختر كلمة مرور جديدة")
            .navigationBarTitleDisplayMode(.inline)
            .interactiveDismissDisabled()
        }
    }

    @ViewBuilder private func fieldError(_ text: String?) -> some View {
        if let text { Text(text).font(.wathb(13)).foregroundStyle(Brand.error) }
    }

    private func submit() {
        currentError = nil; newError = nil; error = nil
        let temporary = session.temporaryPassword ?? current
        if temporary.isEmpty { currentError = "اكتب كلمة المرور المؤقتة التي أعطاك إياها فريق وَثْب"; return }
        if new.count < 8 { newError = "كلمة المرور الجديدة ٨ أحرف على الأقل"; return }
        if new != confirm { newError = "كلمتا المرور غير متطابقتين"; return }
        if new == temporary { newError = "اختر كلمة مرور مختلفة عن المؤقتة"; return }
        busy = true
        Task {
            defer { busy = false }
            do {
                try await API.changePassword(current: temporary, new: new)
                session.passwordChanged()
            } catch let e as APIError where e.status == 400 {
                let fields = e.field("fields") as? [String: Any]
                currentError = Self.first(fields?["current_password"])
                newError = Self.first(fields?["new_password"])
                if currentError != nil, !needsCurrent {
                    // The remembered password was refused: ask for it.
                    session.temporaryPassword = nil
                }
                if currentError == nil && newError == nil { error = e.localizedDescription }
            } catch {
                self.error = error.localizedDescription
            }
        }
    }

    private static func first(_ value: Any?) -> String? {
        switch value {
        case let s as String: return s
        case let a as [Any]: return a.first.flatMap { first($0) }
        default: return nil
        }
    }
}
