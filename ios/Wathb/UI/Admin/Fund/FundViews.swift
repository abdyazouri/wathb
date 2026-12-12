import SwiftUI

/// «صندوق وَثْب»: the only place where Wathb holds money. Donations come from Chuffed, reach the fund's account in
/// transfers, and wait in a pool per category.
struct FundHubView: View {
    var body: some View {
        ScrollView {
            VStack(spacing: 10) {
                AdminToolRow(title: "فحص الأربعاء", subtitle: "النصاب والأوعية، وأي البرامج تُفعَّل هذا الأسبوع",
                             icon: "calendar.badge.checkmark") { FundCheckView() }
                AdminToolRow(title: "الدفع اليومي", subtitle: "حصة كل منشأة عن كل يوم أكّد فيه عمالها استلام أجورهم",
                             icon: "calendar.day.timeline.left") { DailyPaymentsView() }
                AdminToolRow(title: "الحملات", subtitle: "حملات Chuffed وحالتها", icon: "megaphone.fill") { CampaignsView() }
                AdminToolRow(title: "التبرعات", subtitle: "في الطريق، وصلت، بلا فئة", icon: "heart.fill") { DonationsView() }
                AdminToolRow(title: "التحويلات", subtitle: "ما وصل إلى حساب الصندوق بالشيكل",
                             icon: "arrow.left.arrow.right.circle.fill") { TransfersView() }
                AdminToolRow(title: "الأوعية", subtitle: "رصيد كل فئة وحركاته", icon: "tray.full.fill") { PoolsView() }
                AdminToolRow(title: "البريد الصادر", subtitle: "رسائل المتبرعين وحالتها، ورسالة تجريبية",
                             icon: "envelope.fill") { OutboxView() }
                AdminToolRow(title: "الإعدادات", subtitle: "رسوم وَثْب ومهلة الفئة", icon: "gearshape.fill") {
                    FundSettingsView()
                }
            }
            .padding(16)
        }
        .background(Brand.background)
        .navigationTitle("صندوق وَثْب")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Shared list scaffolding: waiting state, error with retry, pull to refresh.
struct FundList<Item: Identifiable, Row: View>: View {
    let items: [Item]?
    let error: String?
    let empty: String
    let reload: () async -> Void
    @ViewBuilder let row: (Item) -> Row

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 8) {
                if let items {
                    if items.isEmpty { MessageView(message: empty) }
                    ForEach(items) { row($0) }
                } else if let error {
                    MessageView(message: error, isError: true) { Task { await reload() } }
                } else {
                    WakingLoadingView()
                }
            }
            .padding(16)
        }
        .refreshable { await reload() }
        .background(Brand.background)
    }
}

enum FundLabels {
    static func state(_ s: String) -> (String, Color) {
        switch s {
        case "IN_TRANSIT": return ("في الطريق", Brand.amber)
        case "UNASSIGNED": return ("وصل، بلا فئة", Brand.secondary)
        default: return ("وصل", Brand.primary)
        }
    }

    static func campaignStatus(_ s: String) -> Color {
        s == "LIVE" ? Brand.primary : (s == "CLOSED" ? Brand.muted : Brand.amber)
    }

    static let statuses: [(String, String)] = [("DRAFT", "مسودة"), ("LIVE", "جارية"), ("CLOSED", "مغلقة")]
    static let currencies = ["USD", "GBP", "EUR", "AUD", "CAD", "ILS"]
}

// MARK: - «الحملات»

struct CampaignsView: View {
    @State private var items: [FundCampaign]?
    @State private var error: String?
    @State private var creating = false
    @State private var toast: String?

    var body: some View {
        FundList(items: items, error: error, empty: "لا حملات بعد.", reload: load) { c in
            VStack(alignment: .leading, spacing: 6) {
                HStack(alignment: .top) {
                    Text(c.titleAr).font(.wathb(16, .medium))
                    Spacer()
                    Menu {
                        ForEach(FundLabels.statuses, id: \.0) { value, label in
                            Button(label) { setStatus(c, value) }.disabled(value == c.status)
                        }
                    } label: { StatusBadge(text: c.statusDisplay, color: FundLabels.campaignStatus(c.status)) }
                }
                Text(c.titleEn).font(.wathb(13)).foregroundStyle(Brand.muted).environment(\.layoutDirection, .leftToRight)
                Text("\(c.kindDisplay) · \(c.donationsCount.arabic) تبرعًا · جُمع \(c.raised.display) من \(c.displayTarget.display)")
                    .font(.wathb(13)).foregroundStyle(Brand.muted)
            }
            .card()
        }
        .navigationTitle("الحملات")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .primaryAction) { Button { creating = true } label: { Label("حملة جديدة", systemImage: "plus") } } }
        .task { await load() }
        .sheet(isPresented: $creating) { NewCampaignSheet { toast = "أُنشئت الحملة"; Task { await load() } } }
        .toast($toast)
    }

    private func load() async {
        do { items = try await API.fundCampaigns(); error = nil }
        catch { if items == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }

    private func setStatus(_ c: FundCampaign, _ status: String) {
        Task {
            do { _ = try await API.setCampaignStatus(c.id, status); await load() }
            catch { toast = error.localizedDescription }
        }
    }
}

struct NewCampaignSheet: View {
    let onCreated: () -> Void
    @State private var titleAr = ""
    @State private var titleEn = ""
    @State private var kind = "PILOT"
    @State private var currency = "USD"
    @State private var target = ""
    @State private var url = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    FormField(label: "العنوان بالعربية", text: $titleAr)
                    FormField(label: "العنوان بالإنجليزية", text: $titleEn)
                    Picker("النوع", selection: $kind) {
                        Text("تجريبية").tag("PILOT")
                        Text("رئيسية").tag("MAIN")
                    }
                    .pickerStyle(.segmented)
                    MenuField(label: "العملة", selection: $currency, options: FundLabels.currencies.map { ($0, $0) })
                    VStack(alignment: .leading, spacing: 6) {
                        Text("الهدف المعروض (\(currency))").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
                        TextField("٠", text: $target).keyboardType(.decimalPad).multilineTextAlignment(.trailing)
                            .font(.wathb(17)).fieldBox()
                    }
                    FormField(label: "رابط Chuffed (اختياري)", text: $url, keyboard: .URL)
                    FieldError(text: error)
                    LoadingButton(title: "إنشاء الحملة", loading: busy) { create() }
                        .disabled(titleAr.isBlank || titleEn.isBlank)
                }
                .padding(20)
            }
            .navigationTitle("حملة جديدة")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
    }

    private func create() {
        guard target.isBlank || Shekels.agorot(target) != nil else { error = "اكتب الهدف بالأرقام."; return }
        busy = true
        Task {
            defer { busy = false }
            do {
                _ = try await API.createCampaign(CampaignCreateRequest(
                    titleAr: titleAr.trimmed, titleEn: titleEn.trimmed, kind: kind, currency: currency,
                    displayTarget: Shekels.agorot(target) ?? 0, chuffedUrl: url.trimmed))
                onCreated()
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}

// MARK: - «التبرعات»

struct DonationsView: View {
    @State private var state: String? = nil
    @State private var items: [FundDonation]?
    @State private var error: String?
    @State private var selected: FundDonation?
    @State private var simulating = false
    @State private var recordingDirect = false
    @State private var toast: String?
    private var session: Session { .shared }

    var body: some View {
        VStack(spacing: 0) {
            FilterChips(options: [(nil, "الكل"), ("in_transit", "في الطريق"), ("received", "وصلت"),
                                  ("unassigned", "بلا فئة")], selection: $state)
            FundList(items: items, error: error, empty: "لا تبرعات هنا.", reload: load) { d in
                Button { selected = d } label: { row(d) }.buttonStyle(.plain)
            }
        }
        .background(Brand.background)
        .navigationTitle("التبرعات")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { recordingDirect = true } label: { Label("تسجيل تبرع مباشر", systemImage: "plus") }
            }
            if session.demoMode {
                ToolbarItem(placement: .primaryAction) {
                    Button { simulating = true } label: { Label("محاكاة تبرع", systemImage: "sparkles") }
                }
            }
        }
        .task(id: state) { await load() }
        .sheet(isPresented: $recordingDirect) {
            DirectDonationSheet { message in toast = message; Task { await load() } }
        }
        .sheet(item: $selected) { d in
            DonationSheet(donation: d) { message in toast = message; Task { await load() } }
        }
        .sheet(isPresented: $simulating) {
            SimulateDonationSheet { message in toast = message; Task { await load() } }
        }
        .toast($toast)
    }

    private func row(_ d: FundDonation) -> some View {
        let (label, color) = d.isReversed ? ("أُلغي بقيد عكسي", Brand.muted) : FundLabels.state(d.state)
        return VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .top) {
                Text(d.donor.firstName.isEmpty ? d.donor.email : d.donor.firstName).font(.wathb(16, .medium))
                Spacer()
                if d.isDirect { StatusBadge(text: "مباشر", color: Brand.tertiary) }
                StatusBadge(text: label, color: color)
            }
            HStack {
                Text(d.amount.display).environment(\.layoutDirection, .leftToRight)
                if let ils = d.ilsReceived { Text("← \(ils.display)") }
            }
            .font(.wathb(14))
            Text(d.categoryDisplay.isEmpty ? "بلا فئة" : d.categoryDisplay).font(.wathb(13)).foregroundStyle(Brand.muted)
            Text(ArabicFormat.date(d.donatedAt)).font(.wathb(12)).foregroundStyle(Brand.muted)
        }
        .card()
    }

    private func load() async {
        do { items = try await API.fundDonations(state: state); error = nil }
        catch { if items == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }
}

struct DonationSheet: View {
    let donation: FundDonation
    let onDone: (String) -> Void
    @State private var category: String
    @State private var busy = false
    @State private var confirmRenew = false
    @State private var reversing = false
    @State private var reason = ""
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    init(donation: FundDonation, onDone: @escaping (String) -> Void) {
        self.donation = donation
        self.onDone = onDone
        _category = State(initialValue: donation.category)
    }

    private var inPool: Bool { donation.state == "RECEIVED" }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 10) {
                    DetailRow(label: "المتبرّع", value: donation.donor.firstName)
                    DetailRow(label: "البريد", value: donation.donor.email)
                    DetailRow(label: "المبلغ", value: donation.amount.display)
                    if let converted = donation.converted { DetailRow(label: "بعملة الحملة", value: converted.display) }
                    if let ils = donation.ilsReceived { DetailRow(label: "الواصل بالشيكل", value: ils.display) }
                    DetailRow(label: "الحالة", value: FundLabels.state(donation.state).0)
                    DetailRow(label: "المصدر", value: donation.sourceDisplay)
                    if donation.isDirect {
                        if let ref = donation.walletReference, !ref.isEmpty { DetailRow(label: "رقم التحويل", value: ref) }
                        if let fee = donation.fee { DetailRow(label: "رسوم وَثْب", value: fee.display) }
                    }
                    DetailRow(label: "التاريخ", value: ArabicFormat.date(donation.donatedAt))
                    if donation.isReversed {
                        Note(text: "أُلغي بقيد عكسي: \(donation.reversalReason ?? ""). بقي في السجل، ورقمه المرجعي متوقف.",
                             background: Brand.errorContainer)
                    }
                    Divider().padding(.vertical, 4)
                    MenuField(label: "الفئة", selection: $category, options: ProgrammeLabels.categories,
                              placeholder: "بلا فئة", disabled: inPool || donation.isReversed)
                    if donation.isReversed {
                        EmptyView()
                    } else if inPool {
                        Text("دخل التبرع وعاء فئته، فلا تتغيّر.").font(.wathb(13)).foregroundStyle(Brand.muted)
                    } else {
                        LoadingButton(title: "حفظ الفئة", loading: busy) { saveCategory() }
                            .disabled(category.isEmpty || category == donation.category)
                    }
                    if !donation.isReversed {
                        Button("رقم مرجعي جديد") { confirmRenew = true }
                            .buttonStyle(OutlineButtonStyle()).disabled(busy).padding(.top, 6)
                        Text("يُرسل إلى «البريد الصادر»، والرقم السابق يتوقف.").font(.wathb(12)).foregroundStyle(Brand.muted)
                    }
                    if donation.isDirect && !donation.isReversed {
                        if donation.canReverse == true {
                            Button("إلغاء بقيد عكسي") { reversing = true }
                                .font(.wathb(15, .medium)).foregroundStyle(Brand.error).padding(.top, 6)
                            Text("لخطأ في التسجيل قبل أي استعمال: قيد يعكس ما دخل الوعاء، ولا يُحذف شيء. ثم سجّله صحيحًا.")
                                .font(.wathb(12)).foregroundStyle(Brand.muted)
                        } else if donation.canReverse == false {
                            Text("استُعمل في الأجور، فلا يُعدّل ولا يُلغى.").font(.wathb(12)).foregroundStyle(Brand.muted)
                        }
                    }
                    FieldError(text: error)
                }
                .padding(20)
            }
            .navigationTitle("تبرع")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إغلاق") { dismiss() } } }
            .alert("رقم مرجعي جديد؟", isPresented: $confirmRenew) {
                Button("إصدار") { renew() }
                Button("تراجع", role: .cancel) {}
            } message: { Text("يصل المتبرّع رقمٌ جديد، والرقم السابق يتوقف.") }
            .alert("إلغاء بقيد عكسي", isPresented: $reversing) {
                TextField("السبب", text: $reason)
                Button("إلغاء التبرع", role: .destructive) { reverse() }
                Button("تراجع", role: .cancel) {}
            } message: { Text("يبقى التبرع في السجل، ويُعكس ما دخل الوعاء، ويتوقف رقمه المرجعي.") }
        }
        .environment(\.layoutDirection, .rightToLeft)
    }

    private func reverse() {
        guard !reason.isBlank else { error = "اكتب سبب الإلغاء."; return }
        busy = true
        Task {
            defer { busy = false }
            do { _ = try await API.reverseDonation(donation.id, reason: reason.trimmed); onDone("أُلغي بقيد عكسي"); dismiss() }
            catch { self.error = error.localizedDescription }
        }
    }

    private func saveCategory() {
        busy = true
        Task {
            defer { busy = false }
            do { _ = try await API.setDonationCategory(donation.id, category); onDone("حُفظت الفئة"); dismiss() }
            catch { self.error = error.localizedDescription }
        }
    }

    private func renew() {
        busy = true
        Task {
            defer { busy = false }
            do { _ = try await API.newDonationReference(donation.id); onDone("أُرسل رقم جديد إلى «البريد الصادر»"); dismiss() }
            catch { self.error = error.localizedDescription }
        }
    }
}

/// «تسجيل تبرع مباشر»: money that reached the fund's wallet without Chuffed. Received at once; the donor gets
/// the usual thank-you email with a reference code.
struct DirectDonationSheet: View {
    let onDone: (String) -> Void
    @State private var shekels = ""
    @State private var date = Date()
    @State private var email = ""
    @State private var name = ""
    @State private var category = ""
    @State private var reference = ""
    @State private var withOriginal = false
    @State private var original = ""
    @State private var currency = "USD"
    @State private var fee = ""
    @State private var categories: [FundCategoryOption]?
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    private var ready: Bool {
        (Shekels.agorot(shekels) ?? 0) > 0 && email.contains("@") && !reference.isBlank
            && (!withOriginal || (Shekels.agorot(original) ?? 0) > 0)
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Text("مال وصل إلى محفظة الصندوق دون Chuffed. يُسجَّل واصلًا فورًا، ويصل المتبرّع رسالة الشكر برقمه المرجعي.")
                        .font(.wathb(14)).foregroundStyle(Brand.muted)
                    ShekelField(label: "المبلغ الواصل إلى المحفظة", text: $shekels)
                    DatePicker("تاريخ الوصول", selection: $date, in: ...Date(), displayedComponents: .date).environment(\.locale, .arabicDigits)
                        .font(.wathb(16))
                    FormField(label: "رقم التحويل إلى المحفظة", text: $reference)
                    FormField(label: "بريد المتبرّع", text: $email, keyboard: .emailAddress, contentType: .emailAddress)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    FormField(label: "الاسم الأول (اختياري)", text: $name)
                    if let categories {
                        MenuField(label: "الفئة (اختياري)", selection: $category,
                                  options: [("", "يختارها المتبرّع")] + categories.map { ($0.value, $0.label) })
                        if categories.isEmpty {
                            Text("لا برامج صندوق الآن: تنتظر الفئة اختيار المتبرّع.").font(.wathb(12))
                                .foregroundStyle(Brand.muted)
                        }
                    }
                    Toggle("المبلغ الأصلي بعملة أخرى", isOn: $withOriginal).font(.wathb(16)).tint(Brand.primary)
                    if withOriginal {
                        MenuField(label: "العملة", selection: $currency,
                                  options: FundLabels.currencies.filter { $0 != "ILS" }.map { ($0, $0) })
                        VStack(alignment: .leading, spacing: 6) {
                            Text("المبلغ الأصلي (\(currency))").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
                            TextField("٠", text: $original).keyboardType(.decimalPad).multilineTextAlignment(.trailing)
                                .font(.wathb(17)).fieldBox()
                        }
                    }
                    ShekelField(label: "رسوم وَثْب (اختياري، لا رسوم إن تُركت)", text: $fee)
                    FieldError(text: error)
                    LoadingButton(title: "تسجيل التبرع", loading: busy) { record() }.disabled(!ready)
                }
                .padding(20)
            }
            .navigationTitle("تسجيل تبرع مباشر")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .task {
            do { categories = try await API.directDonationOptions().categories }
            catch { self.error = error.localizedDescription; categories = [] }
        }
    }

    private func record() {
        guard let agorot = Shekels.agorot(shekels) else { return }
        let feeAgorot = fee.isBlank ? 0 : (Shekels.agorot(fee) ?? -1)
        guard feeAgorot >= 0 else { error = "اكتب الرسوم رقمًا، أو اتركها."; return }
        busy = true
        error = nil
        Task {
            defer { busy = false }
            do {
                let d = try await API.recordDirectDonation(DirectDonationRequest(
                    ilsReceived: agorot, receivedOn: APIDate.string(date), email: email.trimmed.lowercased(),
                    firstName: name.trimmed, category: category, walletReference: reference.trimmed,
                    originalAmount: withOriginal ? Shekels.agorot(original) : nil,
                    originalCurrency: withOriginal ? currency : nil, fee: feeAgorot))
                onDone("سُجّل تبرع مباشر \(d.ilsReceived?.display ?? ""). رسالة الشكر في «البريد الصادر».")
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}

/// The demo service only: a donation signed and posted through the real webhook handler.
struct SimulateDonationSheet: View {
    let onDone: (String) -> Void
    @State private var email = "donor@example.com"
    @State private var name = ""
    @State private var amount = "25"
    @State private var currency = "USD"
    @State private var category = "CONSTRUCTION"
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Note(text: "على الخادم التجريبي فقط: تبرع موقّع يمرّ بمعالج Chuffed الحقيقي.", background: Brand.note)
                    FormField(label: "البريد", text: $email, keyboard: .emailAddress)
                    FormField(label: "الاسم الأول", text: $name)
                    MenuField(label: "العملة", selection: $currency, options: FundLabels.currencies.map { ($0, $0) })
                    VStack(alignment: .leading, spacing: 6) {
                        Text("المبلغ (\(currency))").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
                        TextField("٠", text: $amount).keyboardType(.decimalPad).multilineTextAlignment(.trailing)
                            .font(.wathb(17)).fieldBox()
                    }
                    MenuField(label: "الفئة", selection: $category, options: [("", "بلا فئة")] + ProgrammeLabels.categories)
                    FieldError(text: error)
                    LoadingButton(title: "محاكاة التبرع", loading: busy) { send() }
                        .disabled(!email.contains("@") || Shekels.agorot(amount) ?? 0 <= 0)
                }
                .padding(20)
            }
            .navigationTitle("محاكاة تبرع")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
    }

    private func send() {
        guard let minor = Shekels.agorot(amount), minor > 0 else { return }
        busy = true
        Task {
            defer { busy = false }
            do {
                let d = try await API.simulateDonation(SimulateDonationRequest(
                    email: email.trimmed.lowercased(), firstName: name.trimmed, amount: minor, currency: currency,
                    category: category))
                onDone("وصل تبرع \(d.amount.display)، وهو الآن في الطريق")
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}

// MARK: - «التحويلات»

struct TransfersView: View {
    @State private var items: [FundTransfer]?
    @State private var error: String?
    @State private var recording = false
    @State private var toast: String?

    var body: some View {
        FundList(items: items, error: error, empty: "لا تحويلات بعد.", reload: load) { t in
            NavigationLink { TransferDetailView(transfer: t) } label: {
                VStack(alignment: .leading, spacing: 4) {
                    HStack {
                        Text(t.ilsReceived.display).font(.wathb(17, .bold)).foregroundStyle(Brand.primary)
                        Spacer()
                        Text(ArabicFormat.date(t.receivedOn)).font(.wathb(13)).foregroundStyle(Brand.muted)
                    }
                    if t.direct == true {
                        Text("تبرع مباشر إلى المحفظة: \(t.bankReference)").font(.wathb(14))
                    } else {
                        Text("الحوالة: \(t.bankReference)").font(.wathb(14))
                        Text("\(t.donationsCount.arabic) تبرعًا").font(.wathb(13)).foregroundStyle(Brand.muted)
                        if t.hasRoute {
                            Text("عبر عملة مشفّرة وصرّاف").font(.wathb(13)).foregroundStyle(Brand.muted)
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .card()
            }
            .buttonStyle(.plain)
        }
        .navigationTitle("التحويلات")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .primaryAction) { Button { recording = true } label: { Label("تسجيل تحويل", systemImage: "plus") } }
        }
        .task { await load() }
        .sheet(isPresented: $recording) { NewTransferSheet { message in toast = message; Task { await load() } } }
        .toast($toast)
    }

    private func load() async {
        do { items = try await API.fundTransfers(); error = nil }
        catch { if items == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }
}

struct TransferDetailView: View {
    let transfer: FundTransfer

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                Text(transfer.ilsReceived.display).font(.wathb(22, .bold)).foregroundStyle(Brand.primary)
                DetailRow(label: "تاريخ الوصول", value: ArabicFormat.date(transfer.receivedOn))
                DetailRow(label: "المبلغ الصافي الواصل", value: transfer.ilsReceived.display)
                DetailRow(label: transfer.direct == true ? "رقم التحويل إلى المحفظة" : "رقم الحوالة",
                          value: transfer.bankReference)
                if transfer.direct != true {
                    DetailRow(label: "التبرعات", value: transfer.donationsCount.arabic)
                    SectionHeading(title: "مسار العملة المشفّرة")
                    if transfer.hasRoute {
                        routeRows
                    } else {
                        Note(text: "لم يُسجَّل مسار عملة مشفّرة لهذا التحويل.", background: Brand.note)
                    }
                }
            }
            .padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .background(Brand.background)
        .navigationTitle("تحويل")
        .navigationBarTitleDisplayMode(.inline)
    }

    @ViewBuilder private var routeRows: some View {
        if let amount = transfer.cryptoAmount, !amount.isEmpty {
            DetailRow(label: "المبلغ المشفّر", value: TransferRoute.cryptoText(amount, asset: transfer.cryptoAsset ?? ""))
        } else if let asset = transfer.cryptoAsset, !asset.isEmpty {
            DetailRow(label: "العملة المشفّرة", value: asset)
        }
        if let tx = transfer.cryptoTransactionId, !tx.isEmpty {
            VStack(alignment: .leading, spacing: 4) {
                Text("رقم المعاملة المشفّرة").font(.wathb(15)).foregroundStyle(Brand.muted)
                Text(tx).font(.system(size: 14, design: .monospaced)).textSelection(.enabled)
                    .environment(\.layoutDirection, .leftToRight)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        if let rate = transfer.brokerRate {
            DetailRow(label: "سعر الصرّاف", value: TransferRoute.rateText(rate.display, currency: transfer.currency ?? ""))
        }
        if let fee = transfer.brokerFee { DetailRow(label: "رسوم الصرّاف", value: fee.display) }
        if let receipt = transfer.brokerReceiptReference, !receipt.isEmpty {
            DetailRow(label: "رقم إيصال الصرّاف", value: receipt)
        }
    }
}

/// The optional crypto route of «تسجيل تحويل»: what is typed → what the server takes.
enum TransferRoute {
    /// The crypto amount as stated on the transfer: "1,250.5", «١٢٥٠٫٥» → "1250.5"; "" when empty; nil when it is not
    /// a positive decimal number. Kept as text: never a Double.
    static func cryptoAmount(_ text: String) -> String? {
        var s = ""
        for c in text.trimmingCharacters(in: .whitespaces) {
            if let d = c.wholeNumberValue, c.isNumber { s.append(String(d)) }
            else if c == "." || c == "٫" { s.append(".") }
            else if c == "," || c == "٬" || c == " " { continue }
            else { return nil }
        }
        if s.isEmpty { return "" }
        let parts = s.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count <= 2, parts.allSatisfy({ !$0.isEmpty }), s.count <= 40,
              s.contains(where: { $0 != "0" && $0 != "." }) else { return nil }
        return s
    }

    /// An optional amount in shekels → agorot: .some(nil) when empty, nil when it is not an amount.
    static func agorot(_ text: String) -> Int?? {
        text.isBlank ? .some(nil) : Shekels.agorot(text).map { .some($0) }
    }

    /// Typed text, trimmed; nil when empty (left out of the request).
    static func text(_ typed: String) -> String? {
        typed.isBlank ? nil : typed.trimmed
    }

    static func cryptoText(_ amount: String, asset: String) -> String {
        asset.isEmpty ? amount : "\(amount) \(asset)"
    }

    static func rateText(_ display: String, currency: String) -> String {
        currency.isEmpty ? "\(display) لكل وحدة من عملة الحملة" : "\(display) لكل \(currency)"
    }
}

struct NewTransferSheet: View {
    let onDone: (String) -> Void
    @State private var date = Date()
    @State private var shekels = ""
    @State private var bankReference = ""
    @State private var cryptoTransactionId = ""
    @State private var cryptoAsset = ""
    @State private var cryptoAmount = ""
    @State private var brokerRate = ""
    @State private var brokerFee = ""
    @State private var brokerReceipt = ""
    @State private var all = true
    @State private var inTransit: [FundDonation]?
    @State private var selected: Set<Int> = []
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    DatePicker("تاريخ الوصول", selection: $date, displayedComponents: .date).environment(\.locale, .arabicDigits).font(.wathb(16))
                    ShekelField(label: "المبلغ الصافي الواصل إلى المحفظة", text: $shekels)
                    FormField(label: "رقم الحوالة في البنك", text: $bankReference)
                    DisclosureGroup {
                        VStack(alignment: .leading, spacing: 14) {
                            FormField(label: "رقم المعاملة المشفّرة", text: $cryptoTransactionId)
                            FormField(label: "رمز العملة المشفّرة (مثل USDT)", text: $cryptoAsset)
                            FormField(label: "المبلغ المشفّر كما في التحويل", text: $cryptoAmount, keyboard: .decimalPad)
                            ShekelField(label: "سعر الصرّاف لوحدة واحدة من عملة الحملة", text: $brokerRate)
                            ShekelField(label: "رسوم الصرّاف", text: $brokerFee)
                            FormField(label: "رقم إيصال الصرّاف", text: $brokerReceipt)
                            Text("كله اختياري. رسوم الصرّاف تُقسم على التبرعات مثل المبلغ، ويرى كل متبرّع حصته منها في بوابته، ولا يرى رقم المعاملة ولا رقم الإيصال.")
                                .font(.wathb(13)).foregroundStyle(Brand.muted)
                        }
                        .padding(.top, 10)
                    } label: {
                        Text("مسار العملة المشفّرة (اختياري)").font(.wathb(16, .medium))
                    }
                    .tint(Brand.primary)
                    Toggle("كل التبرعات التي في الطريق", isOn: $all).font(.wathb(16)).tint(Brand.primary)
                    if let inTransit {
                        Text("في الطريق: \(inTransit.count.arabic) تبرعًا").font(.wathb(14)).foregroundStyle(Brand.muted)
                        if !all {
                            ForEach(inTransit) { d in
                                Button { toggle(d.id) } label: {
                                    HStack {
                                        Image(systemName: selected.contains(d.id) ? "checkmark.circle.fill" : "circle")
                                            .foregroundStyle(selected.contains(d.id) ? Brand.primary : Brand.muted)
                                        Text(d.donor.firstName.isEmpty ? d.donor.email : d.donor.firstName)
                                        Spacer()
                                        Text(d.amount.display).environment(\.layoutDirection, .leftToRight)
                                    }
                                    .font(.wathb(15)).card()
                                }
                                .buttonStyle(.plain)
                            }
                        }
                    } else {
                        WakingLoadingView().frame(minHeight: 100)
                    }
                    Text("يُقسم المبلغ على التبرعات حسب قيمتها بعملة الحملة، وتدخل التبرعات ذات الفئة أوعيتها.")
                        .font(.wathb(13)).foregroundStyle(Brand.muted)
                    FieldError(text: error)
                    LoadingButton(title: "تسجيل التحويل", loading: busy) { record() }
                        .disabled(Shekels.agorot(shekels) ?? 0 <= 0 || bankReference.isBlank || (!all && selected.isEmpty))
                }
                .padding(20)
            }
            .navigationTitle("تسجيل تحويل")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .task {
            do { inTransit = try await API.fundDonations(state: "in_transit") }
            catch { self.error = error.localizedDescription; inTransit = [] }
        }
    }

    private func toggle(_ id: Int) {
        if selected.contains(id) { selected.remove(id) } else { selected.insert(id) }
    }

    private func record() {
        guard let agorot = Shekels.agorot(shekels) else { return }
        guard let amount = TransferRoute.cryptoAmount(cryptoAmount) else {
            error = "اكتب المبلغ المشفّر رقمًا موجبًا كما في التحويل، مثل 1250.5."
            return
        }
        guard let rate = TransferRoute.agorot(brokerRate), let fee = TransferRoute.agorot(brokerFee) else {
            error = "اكتب سعر الصرّاف ورسومه بالشيكل، مثل ٣٫٦٥."
            return
        }
        busy = true
        error = nil
        Task {
            defer { busy = false }
            do {
                var request = TransferCreateRequest(
                    receivedOn: APIDate.string(date), ilsReceived: agorot, bankReference: bankReference.trimmed,
                    donationIds: all ? nil : Array(selected).sorted(), allInTransit: all ? true : nil)
                request.cryptoTransactionId = TransferRoute.text(cryptoTransactionId)
                request.cryptoAsset = TransferRoute.text(cryptoAsset)
                request.cryptoAmount = TransferRoute.text(amount)
                request.brokerRateAgorot = rate
                request.brokerFeeAgorot = fee
                request.brokerReceiptReference = TransferRoute.text(brokerReceipt)
                let t = try await API.recordTransfer(request)
                onDone("سُجّل تحويل \(t.ilsReceived.display) لـ\(t.donationsCount.arabic) تبرعًا")
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}

// MARK: - «الأوعية»

struct PoolsView: View {
    @State private var pools: FundPools?
    @State private var error: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                if let pools {
                    HStack(spacing: 10) {
                        tile("بلا فئة", pools.unassigned.display, "\(pools.unassignedCount.arabic) تبرعًا وصل")
                        tile("في الطريق", "\(pools.inTransit.count.arabic) تبرعًا",
                             pools.inTransit.byCurrency.map(\.display).joined(separator: " · "))
                    }
                    tile("رسوم وَثْب المعلنة (\(pools.feePercent.arabic)٪)", pools.fees.display, nil)
                    ForEach(pools.shortfalls) { a in
                        Note(text: "عجز: «\(a.programme)» لأسبوع \(FundWeekLabels.saturday(a.weekStart)) ينقصه \(a.amount.display) (يوم وُثّق بعد التسوية والوعاء لا يكفي).",
                             background: Brand.error.opacity(0.12), foreground: Brand.error)
                    }
                    SectionHeading(title: "الأوعية حسب الفئة")
                    if pools.categories.isEmpty { Note(text: "لا رصيد في أي فئة بعد.", background: Brand.note) }
                    ForEach(pools.categories) { pool in
                        NavigationLink { PoolEntriesView(pool: pool) } label: {
                            HStack {
                                Text(pool.label).font(.wathb(16, .medium))
                                Spacer()
                                Text(pool.balance.display).font(.wathb(17, .bold)).foregroundStyle(Brand.primary)
                                Image(systemName: "chevron.left").font(.system(size: 13)).foregroundStyle(Brand.muted)
                            }
                            .card()
                        }
                        .buttonStyle(.plain)
                    }
                } else if let error {
                    MessageView(message: error, isError: true) { Task { await load() } }
                } else {
                    WakingLoadingView()
                }
            }
            .padding(16)
        }
        .refreshable { await load() }
        .background(Brand.background)
        .navigationTitle("الأوعية")
        .navigationBarTitleDisplayMode(.inline)
        .task { await load() }
    }

    private func tile(_ label: String, _ value: String, _ sub: String?) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label).font(.wathb(13)).foregroundStyle(Brand.muted)
            Text(value).font(.wathb(18, .bold)).foregroundStyle(Brand.primary)
            if let sub, !sub.isEmpty { Text(sub).font(.wathb(12)).foregroundStyle(Brand.muted) }
        }
        .frame(maxWidth: .infinity, alignment: .topLeading)
        .card()
    }

    private func load() async {
        do { pools = try await API.fundPools(); error = nil }
        catch { self.error = error.localizedDescription }
    }
}

struct PoolEntriesView: View {
    let pool: FundPool

    var body: some View {
        FundList(items: pool.entries, error: nil, empty: "لا حركات.", reload: {}) { e in
            HStack {
                VStack(alignment: .leading, spacing: 3) {
                    Text(e.kindDisplay).font(.wathb(15, .medium))
                    if let programme = e.programme {
                        Text(e.weekStart.map { "\(programme) · أسبوع \(FundWeekLabels.saturday($0))" } ?? programme)
                            .font(.wathb(13)).foregroundStyle(Brand.muted)
                    }
                    Text(ArabicFormat.date(e.createdAt)).font(.wathb(12)).foregroundStyle(Brand.muted)
                }
                Spacer()
                Text(e.amount.display).font(.wathb(16, .bold))
                    .foregroundStyle(e.amount.amount < 0 ? Brand.error : Brand.primary)
            }
            .card()
        }
        .navigationTitle("\(pool.label): \(pool.balance.display)")
        .navigationBarTitleDisplayMode(.inline)
    }
}

// MARK: - «البريد الصادر»

enum OutboxLabels {
    static func color(_ status: String?) -> Color {
        switch status {
        case "SENT": return Brand.primary
        case "FAILED": return Brand.error
        default: return Brand.amber
        }
    }
}

struct OutboxView: View {
    @State private var items: [FundOutboxEmail]?
    @State private var sending: OutboxSending?
    @State private var error: String?
    @State private var testing = false

    var body: some View {
        FundList(items: items, error: error, empty: "لا رسائل بعد.", reload: load) { e in
            NavigationLink { OutboxEmailView(email: e) { await load() } } label: {
                VStack(alignment: .leading, spacing: 4) {
                    HStack(alignment: .top) {
                        Text(e.subject).font(.wathb(15, .medium)).multilineTextAlignment(.leading)
                        Spacer()
                        if let label = e.statusDisplay {
                            StatusBadge(text: label, color: OutboxLabels.color(e.status))
                        }
                    }
                    Text(e.toEmail).font(.wathb(13)).foregroundStyle(Brand.muted)
                    Text(ArabicFormat.date(e.createdAt)).font(.wathb(12)).foregroundStyle(Brand.muted)
                }
                .card()
            }
            .buttonStyle(.plain)
        }
        .safeAreaInset(edge: .top) {
            if let sending, !sending.sending {
                Note(text: sending.problem, background: Brand.note).padding(.horizontal, 16).padding(.top, 8)
            }
        }
        .navigationTitle("البريد الصادر")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { testing = true } label: { Label("رسالة تجريبية", systemImage: "paperplane") }
            }
        }
        .sheet(isPresented: $testing) { TestEmailSheet() }
        .task { await load() }
    }

    private func load() async {
        do { items = try await API.fundOutbox(); error = nil }
        catch { self.error = error.localizedDescription }
        sending = try? await API.outboxSending()
    }
}

struct OutboxEmailView: View {
    @State var email: FundOutboxEmail
    var onChange: () async -> Void = {}
    @State private var busy = false
    @State private var toast: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                statusSection
                DetailRow(label: "إلى", value: email.toEmail)
                Text(email.subject).font(.wathb(16, .bold))
                Text(email.body).font(.wathb(15)).textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(16)
        }
        .background(Brand.background)
        .navigationTitle("رسالة")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
    }

    @ViewBuilder private var statusSection: some View {
        if let status = email.status {
            HStack {
                StatusBadge(text: email.statusDisplay ?? status, color: OutboxLabels.color(status))
                Spacer()
                if let attempts = email.attempts, attempts > 0 {
                    Text("المحاولات: \(attempts.arabic) من ٥").font(.wathb(13)).foregroundStyle(Brand.muted)
                }
            }
            if status == "SENT", let sentAt = email.sentAt {
                Note(text: "أُرسلت في \(ArabicFormat.date(sentAt)). الرقم المرجعي محجوب هنا، ووصل المتبرّع كاملًا.",
                     background: Brand.successContainer)
            } else if status == "PENDING" {
                Note(text: (email.attempts ?? 0) == 0 ? "لم تُرسل بعد."
                     : "لم تُرسل بعد، وتُعاد المحاولة تلقائيًا (خمس محاولات في الأكثر).", background: Brand.note)
            }
            if let lastError = email.lastError, !lastError.isEmpty {
                Note(text: lastError, background: Brand.errorContainer)
            }
            if email.canResend == true {
                LoadingButton(title: "إرسال مرة أخرى", loading: busy) { resend() }
            }
        } else {
            Note(text: "لم تُرسل أي رسالة بعد: هذا ما سيصل المتبرّع.", background: Brand.note)
        }
    }

    private func resend() {
        busy = true
        Task {
            defer { busy = false }
            do {
                email = try await API.resendOutboxEmail(email.id)
                toast = email.status == "SENT" ? "أُرسلت" : (email.lastError ?? "لم تُرسل بعد")
                await onChange()
            } catch { toast = error.localizedDescription }
        }
    }
}

/// «رسالة تجريبية»: a short email to an address the admin types; the provider's answer in plain Arabic.
struct TestEmailSheet: View {
    @State private var to = ""
    @State private var busy = false
    @State private var result: TestEmailResult?
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Text("رسالة قصيرة بالإنجليزية والعربية، من عنوان الصندوق، إلى العنوان الذي تكتبه. لا تُحفظ.")
                        .font(.wathb(14)).foregroundStyle(Brand.muted)
                    FormField(label: "إلى", text: $to, keyboard: .emailAddress, contentType: .emailAddress)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    FieldError(text: error)
                    LoadingButton(title: "إرسال", loading: busy) { send() }.disabled(to.isBlank)
                    if let result {
                        Note(text: result.message, background: result.ok ? Brand.successContainer : Brand.errorContainer)
                        if !result.providerAnswer.isEmpty {
                            DetailRow(label: "ردّ المزوّد", value: result.providerAnswer)
                        }
                    }
                }
                .padding(20)
            }
            .navigationTitle("رسالة تجريبية")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إغلاق") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.medium, .large])
    }

    private func send() {
        busy = true; error = nil; result = nil
        Task {
            defer { busy = false }
            do { result = try await API.sendTestEmail(to: to.trimmed) }
            catch { self.error = error.localizedDescription }
        }
    }
}

// MARK: - «الإعدادات»

struct FundSettingsView: View {
    @State private var settings: FundSettingsData?
    @State private var saved: FundSettingsData?
    @State private var rate = ""
    @State private var error: String?
    @State private var busy = false
    @State private var toast: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                if let binding = Binding($settings) {
                    Stepper(value: binding.feePercent, in: 0...50) {
                        Text("رسوم وَثْب المعلنة: \(binding.wrappedValue.feePercent.arabic)٪").font(.wathb(16))
                    }
                    Text("تُخصم من حصة كل تبرع حين يدخل وعاءه، وتُسجّل في حساب الرسوم.").font(.wathb(13)).foregroundStyle(Brand.muted)
                    Stepper(value: binding.fallbackHours, in: 1...168) {
                        Text("مهلة الفئة (ساعات): \(binding.wrappedValue.fallbackHours.arabic)").font(.wathb(16))
                    }
                    Text("تُحسب من وقت التبرع. بعدها يأخذ التبرع بلا فئة فئته المقترحة، أو الفئة الأحوج إن لم يبقَ فيها برنامج، ويُبلَّغ المتبرّع.")
                        .font(.wathb(13)).foregroundStyle(Brand.muted)
                    FormField(label: "سعر الصرف التقديري (أغورة لكل وحدة من عملة الحملة)", text: $rate,
                              keyboard: .numberPad, arabicDigits: true)
                        .onChange(of: rate) { _, value in settings?.estimatedRateAgorot = Self.agorot(value) }
                    Text(rateNote(binding.wrappedValue.estimatedRateAgorot)).font(.wathb(13)).foregroundStyle(Brand.muted)
                    FieldError(text: error)
                    LoadingButton(title: "حفظ", loading: busy) { save() }.disabled(settings == saved)
                } else if let error {
                    MessageView(message: error, isError: true) { Task { await load() } }
                } else {
                    WakingLoadingView()
                }
            }
            .padding(20)
        }
        .background(Brand.background)
        .navigationTitle("إعدادات الصندوق")
        .navigationBarTitleDisplayMode(.inline)
        .task { await load() }
        .toast($toast)
    }

    /// What the admin typed → agorot, at most 100000 (the server's limit).
    static func agorot(_ text: String) -> Int { min(Int(String(text.asciiDigits.prefix(6))) ?? 0, 100_000) }

    private func rateNote(_ agorot: Int) -> String {
        let use = "لسطر «أيام العمل» في رسالة الشكر، إلى أن يصل أول تحويل بعملة الحملة فيُستعمل سعره الفعلي."
        guard agorot > 0 else { return "صفر: لا يظهر السطر قبل أول تحويل. " + use }
        let shekels = "\(agorot / 100)٫\(String(format: "%02d", agorot % 100))".arabicDigits
        return "\(shekels) ₪ لكل وحدة (مثل الدولار). " + use
    }

    private func load() async {
        do {
            settings = try await API.fundSettings(); saved = settings; error = nil
            rate = settings.map { String($0.estimatedRateAgorot).arabicDigits } ?? ""
        }
        catch { self.error = error.localizedDescription }
    }

    private func save() {
        guard let settings else { return }
        busy = true
        Task {
            defer { busy = false }
            do {
                saved = try await API.saveFundSettings(settings); self.settings = saved; toast = "حُفظت الإعدادات"; error = nil
                rate = saved.map { String($0.estimatedRateAgorot).arabicDigits } ?? rate
            }
            catch { self.error = error.localizedDescription }
        }
    }
}
