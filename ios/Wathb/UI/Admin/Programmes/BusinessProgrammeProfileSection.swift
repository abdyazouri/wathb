import SwiftUI

/// «فئة المنشأة وقدرتها» on the admin business page: the category of its work opportunities and how many Wathb
/// workers a day it can take. Used for programme suggestions and the weekly cap (capacity × operating days).
struct BusinessProgrammeProfileSection: View {
    let business: AdminBusiness
    @State private var category: String
    @State private var capacity: String
    @State private var publicName: Bool
    @State private var wallet: String
    @State private var provider: String
    @State private var busy = false
    @State private var message: String?
    @State private var failed = false

    init(business: AdminBusiness) {
        self.business = business
        _category = State(initialValue: business.category ?? "")
        _capacity = State(initialValue: business.capacity.map { String($0) } ?? "")
        _publicName = State(initialValue: business.publicNameConsent ?? false)
        _wallet = State(initialValue: business.supportWallet ?? "")
        _provider = State(initialValue: business.supportWalletProvider ?? "JAWWAL_PAY")
    }

    static let providers: [(String, String)] = [("JAWWAL_PAY", "جوال باي"), ("PALPAY", "بال باي"),
                                                ("BANK_OF_PALESTINE", "بنك فلسطين"), ("OTHER", "أخرى")]

    private var capacityValue: Int? { Int(capacity.asciiDigits) }
    private var capacityInvalid: Bool { !capacity.isBlank && !(1...1000).contains(capacityValue ?? 0) }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("فئة المنشأة وقدرتها").font(.wathb(15, .bold))
            MenuField(label: "الفئة", selection: $category, options: [("", "بلا فئة")] + ProgrammeLabels.categories)
            FormField(label: "القدرة: عدد عمال وَثْب في اليوم", text: $capacity, keyboard: .numberPad)
            if capacityInvalid { FieldError(text: "القدرة من ١ إلى ١٠٠٠، أو اتركها فارغة.") }
            Text("محفظة استلام الدعم").font(.wathb(15, .bold)).padding(.top, 6)
            FormField(label: "رقم المحفظة", text: $wallet, keyboard: .phonePad)
            MenuField(label: "المزوّد", selection: $provider, options: Self.providers)
            Text("يدفع صندوق وَثْب إليها حصة المنشأة يوميًا. للمشرف فقط: لا تظهر للمتبرعين ولا للمؤسسات ولا في التقارير.")
                .font(.wathb(12)).foregroundStyle(Brand.muted)
            Toggle("إظهار اسم المنشأة للمتبرعين", isOn: $publicName).font(.wathb(15)).tint(Brand.primary)
            Text("بموافقة المنشأة فقط. بدونها تظهر في بوابة المتبرع «منشأة بناء وترميم ٢» مثلًا.")
                .font(.wathb(12)).foregroundStyle(Brand.muted)
            if let message {
                Text(message).font(.wathb(14)).foregroundStyle(failed ? Brand.error : Brand.primary)
            }
            LoadingButton(title: "حفظ", loading: busy) { save() }
                .disabled(capacityInvalid)
        }
        .padding(.top, 8)
    }

    private func save() {
        busy = true
        message = nil
        Task {
            defer { busy = false }
            do {
                let saved = try await API.setProgrammeProfile(business: business.id, category: category,
                                                              capacity: capacity.isBlank ? nil : capacityValue,
                                                              publicNameConsent: publicName,
                                                              supportWallet: wallet.filter { $0.isNumber || $0 == "+" }.asciiDigitsKeepingPlus,
                                                              supportWalletProvider: wallet.isBlank ? "" : provider)
                category = saved.category
                capacity = saved.capacity.map { String($0) } ?? ""
                publicName = saved.publicNameConsent ?? publicName
                wallet = saved.supportWallet ?? wallet
                failed = false
                message = "حُفظ"
            } catch {
                failed = true
                message = error.localizedDescription
            }
        }
    }
}
