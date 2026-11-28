import SwiftUI
import UniformTypeIdentifiers

/// «إعادة تعيين كلمة المرور» for a worker or a business: confirm, reset on the server, then show the
/// temporary password once. It is never stored or logged; the copy expires from the clipboard.
struct PasswordResetButton: View {
    let accountName: String
    let reset: () async throws -> String
    @State private var confirming = false
    @State private var busy = false
    @State private var temporary: TemporaryPassword?
    @State private var error: String?

    var body: some View {
        Button { confirming = true } label: {
            if busy { ProgressView() } else { Label("إعادة تعيين كلمة المرور", systemImage: "key.fill") }
        }
        .buttonStyle(OutlineButtonStyle(color: Brand.secondary))
        .disabled(busy)
        .alert("إعادة تعيين كلمة المرور", isPresented: $confirming) {
            Button("إعادة التعيين", role: .destructive) { Task { await perform() } }
            Button("إلغاء", role: .cancel) {}
        } message: {
            Text("سيُسجَّل خروج \(accountName) من كل أجهزته، وتظهر لك كلمة مرور مؤقتة مرة واحدة يغيّرها عند أول دخول. تأكد من هويته قبل المتابعة.")
        }
        .alert("تعذّرت إعادة التعيين", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("حسنًا", role: .cancel) {}
        } message: {
            Text(error ?? "")
        }
        .sheet(item: $temporary) { TemporaryPasswordSheet(password: $0.value) }
    }

    private func perform() async {
        busy = true
        defer { busy = false }
        do { temporary = TemporaryPassword(value: try await reset()) }
        catch let e as APIError where e.status == 403 { error = "ليس لديك صلاحية إدارية" }
        catch { self.error = error.localizedDescription }
    }
}

private struct TemporaryPassword: Identifiable {
    let id = UUID()
    let value: String
}

private struct TemporaryPasswordSheet: View {
    let password: String
    @State private var copied = false
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            VStack(spacing: 18) {
                Text("كلمة المرور المؤقتة").font(.wathb(16)).foregroundStyle(Brand.muted)
                Text(password)
                    .font(.system(size: 28, weight: .bold, design: .monospaced))
                    .environment(\.layoutDirection, .leftToRight)
                    .textSelection(.enabled)
                    .padding(.vertical, 14).padding(.horizontal, 18)
                    .background(Brand.field, in: RoundedRectangle(cornerRadius: 12))
                Button {
                    // Local only and gone from the clipboard after two minutes.
                    UIPasteboard.general.setItems([[UTType.plainText.identifier: password]],
                                                  options: [.localOnly: true, .expirationDate: Date().addingTimeInterval(120)])
                    copied = true
                } label: {
                    Label(copied ? "تم النسخ" : "نسخ", systemImage: copied ? "checkmark" : "doc.on.doc")
                }
                .buttonStyle(OutlineButtonStyle())
                Text("أعطها لصاحب الحساب بعد التأكد من هويته. لن تظهر مرة أخرى.")
                    .font(.wathb(15)).multilineTextAlignment(.center)
                Spacer()
                Button("تم") { dismiss() }.buttonStyle(PrimaryButtonStyle())
            }
            .padding(24)
            .background(Brand.background)
            .navigationTitle("إعادة تعيين كلمة المرور")
            .navigationBarTitleDisplayMode(.inline)
        }
        .environment(\.layoutDirection, .rightToLeft)
        .interactiveDismissDisabled()
    }
}
