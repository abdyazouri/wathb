import SwiftUI

/// «محفظة استلام الأجر» on «حسابي» for a worker (only with wage_wallet_choice_enabled): where wages go, and «تغيير».
struct WageWalletRow: View {
    @Binding var toast: String?
    @State private var wallet: WageWallet?
    @State private var changing = false

    var body: some View {
        VStack(alignment: .leading) {
            if let wallet {
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("محفظة استلام الأجر").font(.wathb(16))
                        Text(wallet.summary).font(.wathb(13)).foregroundStyle(Brand.muted)
                    }
                    Spacer()
                    Button("تغيير") { changing = true }.buttonStyle(OutlineButtonStyle(color: Brand.primary))
                }
            }
        }
        .task { wallet = try? await API.wageWallet() }
        .sheet(isPresented: $changing) {
            if let wallet {
                WageWalletSheet(wallet: wallet) { saved in
                    self.wallet = saved
                    toast = "تغيّرت محفظة استلام أجرك"
                }
            }
        }
    }
}

struct WageWalletSheet: View {
    let wallet: WageWallet
    let onSaved: (WageWallet) -> Void
    @State private var provider = ""
    @State private var useRegistered = true
    @State private var number = ""
    @State private var password = ""
    @State private var confirming = false
    @State private var registeredPhone = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    if confirming && wallet.verification == "sms" {
                        // The code goes to the registered number; the change is saved with it.
                        CodeEntryView(phone: registeredPhone, send: { try await API.sendWageWalletCode() },
                                      verify: { code in try await save(code: code) }, verifyTitle: "حفظ")
                    } else {
                        form
                    }
                }
                .padding(20)
            }
            .background(Brand.background)
            .navigationTitle("محفظة استلام الأجر")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
            .task { registeredPhone = (try? await API.me())?.phone ?? "" }
            .onAppear {
                if provider.isEmpty {
                    provider = wallet.provider
                    useRegistered = wallet.usesRegisteredPhone
                    number = wallet.usesRegisteredPhone ? "" : wallet.wallet.localPhone
                }
            }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .interactiveDismissDisabled(busy)
    }

    @ViewBuilder private var form: some View {
        Text("تُحوَّل إليها أجور فرص العمل التي تقبلها بعد التغيير. ما قبلته من قبل يبقى على محفظته.")
            .font(.wathb(14)).foregroundStyle(Brand.muted)
        Picker("الجهة", selection: $provider) {
            ForEach(wallet.providers, id: \.value) { Text($0.name).tag($0.value) }
        }
        .pickerStyle(.segmented)
        Toggle("رقمي المسجّل", isOn: $useRegistered).font(.wathb(16)).tint(Brand.primary)
        if !useRegistered {
            FormField(label: "رقم الجوال في المحفظة", text: $number, keyboard: .phonePad)
        }
        if wallet.verification == "password" {
            PasswordField(label: "كلمة المرور الحالية", text: $password)
        }
        FieldError(text: error)
        LoadingButton(title: wallet.verification == "sms" ? "متابعة" : "حفظ", loading: busy) {
            if !useRegistered && !WageWalletChange.isMobile(number) {
                error = "اكتب رقم جوال فلسطيني، مثل 0599123456."
            } else if wallet.verification == "sms" {
                error = nil
                confirming = true
            } else {
                Task { try? await save(code: "") }
            }
        }
        .disabled((!useRegistered && number.isBlank) || (wallet.verification == "password" && password.isEmpty))
    }

    private func save(code: String) async throws {
        busy = true
        error = nil
        defer { busy = false }
        do {
            let saved = try await API.changeWageWallet(.make(provider: provider, useRegisteredPhone: useRegistered,
                                                             typed: number, verification: wallet.verification,
                                                             code: code, password: password))
            onSaved(saved)
            dismiss()
        } catch {
            self.error = error.localizedDescription  // the code step shows its own error (CodeEntryView)
            throw error
        }
    }
}

/// Admin «تغيير محفظة الأجر» for one assignment whose wage is not declared paid yet.
struct PayeeWalletSheet: View {
    let assignment: String
    let jobTitle: String
    let onDone: (String) -> Void
    @State private var provider = "JAWWAL_PAY"
    @State private var number = ""
    @State private var note = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    private static let providers = [("JAWWAL_PAY", "Jawwal Pay"), ("PALPAY", "PalPay"), ("BANK_OF_PALESTINE", "بنك فلسطين")]

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Text("لهذه المهمة وحدها: «\(jobTitle)». يصل صاحب العمل إشعار بالمحفظة الجديدة.")
                        .font(.wathb(14)).foregroundStyle(Brand.muted)
                    if Session.shared.wageWalletChoiceEnabled {
                        Picker("الجهة", selection: $provider) {
                            ForEach(Self.providers, id: \.0) { Text($0.1).tag($0.0) }
                        }
                        .pickerStyle(.segmented)
                    }
                    FormField(label: "رقم الجوال في المحفظة", text: $number, keyboard: .phonePad)
                    FormField(label: "السبب (مطلوب)", text: $note)
                    FieldError(text: error)
                    LoadingButton(title: "حفظ", loading: busy) { save() }
                        .disabled(number.isBlank || note.isBlank)
                }
                .padding(20)
            }
            .background(Brand.background)
            .navigationTitle("تغيير محفظة الأجر")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
    }

    private func save() {
        busy = true
        error = nil
        Task {
            defer { busy = false }
            do {
                let typed = number.trimmed
                let r = try await API.setPayeeWallet(assignment: assignment, PayeeWalletRequest(
                    provider: provider, wallet: (typed.hasPrefix("+") ? "+" : "") + typed.asciiDigits, note: note.trimmed))
                onDone("صارت محفظة الأجر: \(r.workerWalletProviderName) \(r.workerWallet.localPhone)")
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}

/// Admin «العمال» ← «محفظة الأجر»: the worker's accepted assignments whose wage is not declared paid yet, to change
/// the wallet frozen on one of them the same day (the worker called: he cannot receive there).
struct WorkerPayableAssignmentsSheet: View {
    let worker: AdminWorker
    @State private var items: [PayableAssignment]?
    @State private var error: String?
    @State private var changing: PayableAssignment?
    @State private var toast: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 10) {
                    if let items {
                        if items.isEmpty { MessageView(message: "لا مهام مقبولة بأجر لم يُعلن دفعه.") }
                        ForEach(items) { a in
                            VStack(alignment: .leading, spacing: 4) {
                                Text(a.jobTitle).font(.wathb(16, .medium))
                                Text("\(a.business) · \(ArabicFormat.date(a.workDate))").font(.wathb(13))
                                    .foregroundStyle(Brand.muted)
                                Text("المحفظة: \(a.workerWalletProviderName) \(a.workerWallet.localPhone)").font(.wathb(14))
                                Button("تغيير محفظة الأجر") { changing = a }.font(.wathb(15, .medium))
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .card()
                        }
                    } else if let error {
                        MessageView(message: error, isError: true) { Task { await load() } }
                    } else {
                        LoadingView().frame(height: 200)
                    }
                }
                .padding(16)
            }
            .background(Brand.background)
            .navigationTitle("محفظة الأجر: \(worker.fullName)")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إغلاق") { dismiss() } } }
            .task { await load() }
            .sheet(item: $changing) { a in
                PayeeWalletSheet(assignment: a.assignment, jobTitle: a.jobTitle) { message in
                    toast = message
                    Task { await load() }
                }
            }
            .toast($toast)
        }
        .environment(\.layoutDirection, .rightToLeft)
    }

    private func load() async {
        do { items = try await API.payableAssignments(worker: worker.id); error = nil }
        catch { self.error = error.localizedDescription }
    }
}
