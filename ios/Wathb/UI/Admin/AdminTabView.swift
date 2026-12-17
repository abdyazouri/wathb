import SwiftUI

/// Admin home: «المنشآت»، «فرص العمل»، «العمال»، «أدوات الإدارة» (الاعتراضات، إرسال إشعار، البلاغات، حسابي).
struct AdminTabView: View {
    var body: some View {
        TabView {
            NavigationStack { AdminBusinessesView() }
                .tabItem { Label("المنشآت", systemImage: "building.2.fill") }
            NavigationStack { AdminJobsView() }
                .tabItem { Label("فرص العمل", systemImage: "briefcase.fill") }
            NavigationStack { AdminWorkersView() }
                .tabItem { Label("العمال", systemImage: "person.2.fill") }
            NavigationStack { AdminToolsView() }
                .tabItem { Label("أدوات الإدارة", systemImage: "wrench.and.screwdriver.fill") }
        }
    }
}

/// «حسابي» for the admin: the signed-in phone, Face ID login and «تسجيل الخروج».
struct AdminAccountView: View {
    @State private var phone: String?
    @State private var deleting = false
    @State private var toast: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                if let phone {
                    Text("الهاتف: \(phone.localPhone)").font(.wathb(15)).foregroundStyle(Brand.muted)
                }
                AccountSection(deleting: $deleting, toast: $toast, canDelete: false)
            }
            .padding(16)
        }
        .background(Brand.background)
        .task { if phone == nil { phone = try? await API.me().phone } }
        .navigationTitle("حسابي")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
    }
}

/// Horizontal filter chips.
struct FilterChips<Value: Hashable>: View {
    let options: [(Value, String)]
    @Binding var selection: Value

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(options, id: \.0) { value, label in
                    let selected = value == selection
                    Button(label) { selection = value }
                        .font(.wathb(14, .medium))
                        .foregroundStyle(selected ? .white : .primary)
                        .padding(.horizontal, 14).padding(.vertical, 7)
                        .background(selected ? Brand.primary : Brand.card, in: Capsule())
                        .overlay(Capsule().stroke(selected ? .clear : Brand.border))
                }
            }
            .padding(.horizontal, 16).padding(.vertical, 8)
        }
    }
}

// MARK: - «المنشآت»

struct AdminBusinessesView: View {
    @State private var filter: String? = nil
    @State private var businesses: [AdminBusiness]?
    @State private var error: String?
    @State private var selected: AdminBusiness?
    @State private var toast: String?

    var body: some View {
        VStack(spacing: 0) {
            FilterChips(options: [(nil, "الكل"), ("PENDING", "معلق"), ("APPROVED", "موافق"),
                                  ("REJECTED", "مرفوض"), ("SUSPENDED", "موقوف")], selection: $filter)
            ScrollView {
                LazyVStack(spacing: 8) {
                    if let businesses {
                        if businesses.isEmpty { MessageView(message: "لا توجد نتائج") }
                        ForEach(businesses) { b in
                            Button { selected = b } label: { row(b) }.buttonStyle(.plain)
                        }
                    } else if let error {
                        MessageView(message: error, isError: true) { Task { await load() } }
                    } else {
                        LoadingView().frame(height: 300)
                    }
                }
                .padding(.horizontal, 16).padding(.bottom, 16)
            }
            .refreshable { await load() }
        }
        .background(Brand.background)
        .task(id: filter) { await load() }
        .navigationTitle("مراجعة المنشآت")
        .navigationBarTitleDisplayMode(.inline)
        .sheet(item: $selected) { b in
            BusinessVerifySheet(business: b) { message in
                toast = message
                Task { await load() }
            }
        }
        .toast($toast)
    }

    private func row(_ b: AdminBusiness) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .top) {
                Text(b.legalName).font(.wathb(16, .medium))
                Spacer()
                StatusBadge(text: AdminLabels.verification(b.verificationStatus), color: AdminLabels.color(b.verificationStatus))
            }
            if let email = b.email, !email.isEmpty { Text(email).font(.wathb(13)).foregroundStyle(Brand.muted) }
            if let city = b.locationCity, !city.isEmpty { Text(city).font(.wathb(13)).foregroundStyle(Brand.muted) }
        }
        .card()
    }

    private func load() async {
        do { businesses = try await API.adminBusinesses(status: filter); error = nil }
        catch { businesses = nil; self.error = error.localizedDescription }
    }
}

struct BusinessVerifySheet: View {
    let business: AdminBusiness
    let onDone: (String) -> Void
    @State private var action: String
    @State private var reason = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL

    init(business: AdminBusiness, onDone: @escaping (String) -> Void) {
        self.business = business
        self.onDone = onDone
        _action = State(initialValue: Self.actions(for: business.verificationStatus).first?.0 ?? "suspend")
    }

    /// Only the actions that change the current status: an approved business can only be suspended.
    static func actions(for status: String) -> [(String, String)] {
        switch status {
        case "APPROVED": return [("suspend", "إيقاف المنشأة")]
        case "REJECTED": return [("approve", "موافقة")]
        case "SUSPENDED": return [("approve", "إعادة التفعيل")]
        default: return [("approve", "موافقة"), ("reject", "رفض")]
        }
    }

    private var needsReason: Bool { action != "approve" }
    private var actions: [(String, String)] { Self.actions(for: business.verificationStatus) }
    @State private var showStatusChange = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 10) {
                    Text("الحالة: \(AdminLabels.verification(business.verificationStatus))").font(.wathb(15))
                    detail("الاسم التجاري", business.tradeName)
                    detail("رقم التسجيل", business.registrationNumber)
                    detail("البريد الإلكتروني", business.email)
                    detail("المدينة", business.locationCity)
                    detail("العنوان", business.locationAddress)
                    detail("جهة الاتصال", business.contactName)
                    HStack {
                        DetailRow(label: "هاتف الاتصال", value: business.contactPhone.localPhone)
                        if let url = Contact.call(business.contactPhone) {
                            Button { openURL(url) } label: { Image(systemName: "phone.fill") }
                        }
                    }
                    detail("تاريخ التوثيق", business.verifiedAt.map { ArabicFormat.date($0) })
                    detail("سبب الإيقاف", business.suspensionReason)
                    PasswordResetButton(accountName: business.legalName) {
                        try await API.resetBusinessPassword(business.id)
                    }
                    .padding(.top, 4)
                    Divider().padding(.vertical, 4)
                    BusinessProgrammeProfileSection(business: business)

                    if business.verificationStatus == "APPROVED" {
                        // Already approved: its jobs come first; suspending stays folded away.
                        AdminBusinessJobsSection(business: business)
                        Divider().padding(.vertical, 6)
                        DisclosureGroup("تغيير الحالة", isExpanded: $showStatusChange) { statusChange }
                            .font(.wathb(15, .bold))
                    } else {
                        Text("اختر الإجراء:").font(.wathb(15, .bold)).padding(.top, 8)
                        statusChange
                        AdminBusinessJobsSection(business: business)
                    }
                }
                .padding(20)
            }
            .navigationTitle(business.legalName)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
    }

    @ViewBuilder private func detail(_ label: String, _ value: String?) -> some View {
        if let value, !value.isBlank { DetailRow(label: label, value: value) }
    }

    @ViewBuilder private var statusChange: some View {
        VStack(alignment: .leading, spacing: 10) {
            if actions.count > 1 {
                Picker("الإجراء", selection: $action) {
                    ForEach(actions, id: \.0) { Text($0.1).tag($0.0) }
                }
                .pickerStyle(.segmented)
            }
            if needsReason {
                FormField(label: "السبب (مطلوب)", text: $reason)
                Text("لا تكتب اسمًا أو رقم هاتف في الملاحظة").font(.wathb(12)).foregroundStyle(Brand.muted)
            }
            if let error { Text(error).font(.wathb(14)).foregroundStyle(Brand.error) }
            LoadingButton(title: actions.count > 1 ? "تأكيد" : (actions.first?.1 ?? "تأكيد"), loading: busy,
                          color: action == "approve" ? Brand.primary : Brand.error) { submit() }
                .disabled(needsReason && reason.isBlank)
                .padding(.top, 8)
        }
        .font(.wathb(15))
    }

    private func submit() {
        busy = true
        Task {
            defer { busy = false }
            do {
                _ = try await API.verifyBusiness(business.id, action: action, reason: needsReason ? reason.trimmed : "")
                onDone("تم تحديث حالة المنشأة")
                dismiss()
            } catch let e as APIError where e.status == 403 {
                error = "ليس لديك صلاحية إدارية"
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}

enum AdminLabels {
    static func verification(_ s: String) -> String {
        AppRules.label("verification_admin", s, ["PENDING": "معلق", "APPROVED": "موافق عليه", "REJECTED": "مرفوض", "SUSPENDED": "موقوف"])
    }

    static func color(_ s: String) -> Color {
        switch s {
        case "APPROVED": return Brand.primary
        case "REJECTED": return Brand.error
        case "SUSPENDED": return Brand.tertiary
        default: return Brand.secondary
        }
    }

    static func jobColor(_ s: String) -> Color {
        switch s {
        case "PUBLISHED": return Brand.primary
        case "PENDING_REVIEW": return Brand.secondary
        case "FILLED", "IN_PROGRESS": return Brand.tertiary
        case "CANCELLED": return Brand.error
        default: return Brand.muted
        }
    }

    static func dispute(_ s: String) -> String {
        AppRules.label("dispute", s, ["OPEN": "مفتوح", "IN_REVIEW": "قيد المراجعة", "RESOLVED": "محلول", "CLOSED": "مغلق"])
    }
}

// MARK: - «العمال»

struct AdminWorkersView: View {
    @State private var verified: Bool? = nil
    @State private var search = ""
    @State private var workers: [AdminWorker]?
    @State private var error: String?
    @State private var busy = false
    @State private var toast: String?
    @State private var suspendTarget: AdminWorker?
    @State private var walletWorker: AdminWorker?

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                TextField("بحث (اسم / هاتف)", text: $search)
                    .font(.wathb(16)).submitLabel(.search)
                    .onSubmit { Task { await load() } }
                    .fieldBox()
                Button("بحث") { Task { await load() } }.buttonStyle(PrimaryButtonStyle()).frame(width: 80)
            }
            .padding(.horizontal, 16).padding(.top, 8)
            FilterChips(options: [(nil, "الكل"), (false, "غير موثّق"), (true, "موثّق")], selection: $verified)
            ScrollView {
                LazyVStack(spacing: 10) {
                    if let workers {
                        if workers.isEmpty { MessageView(message: "لا يوجد عمال مطابقون") }
                        ForEach(workers) { row($0) }
                    } else if let error {
                        MessageView(message: error, isError: true) { Task { await load() } }
                    } else {
                        LoadingView().frame(height: 300)
                    }
                }
                .padding(.horizontal, 16).padding(.bottom, 16)
            }
            .refreshable { await load() }
        }
        .background(Brand.background)
        .task(id: verified) { await load() }
        .navigationTitle("العمال")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
        .sheet(item: $walletWorker) { w in WorkerPayableAssignmentsSheet(worker: w) }
        .alert("إيقاف العامل", isPresented: Binding(get: { suspendTarget != nil }, set: { if !$0 { suspendTarget = nil } })) {
            Button("إيقاف", role: .destructive) { if let w = suspendTarget { act(w, "suspend") } }
            Button("إلغاء", role: .cancel) {}
        } message: {
            Text("هل تريد إيقاف \(suspendTarget?.fullName ?? "")؟")
        }
    }

    private func row(_ w: AdminWorker) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .top) {
                Text(w.fullName).font(.wathb(16, .medium))
                Spacer()
                StatusBadge(text: w.isVerified ? "موثّق" : "غير موثّق", color: w.isVerified ? Brand.primary : Brand.muted)
            }
            Text(w.phone.localPhone).font(.wathb(13)).foregroundStyle(Brand.muted)
            if let city = w.locationCity, !city.isEmpty { Text(city).font(.wathb(13)).foregroundStyle(Brand.muted) }
            if w.isVerified {
                Button("إيقاف") { suspendTarget = w }.buttonStyle(OutlineButtonStyle(color: Brand.error)).disabled(busy)
            } else {
                Button("توثيق") { act(w, "verify") }.buttonStyle(PrimaryButtonStyle()).disabled(busy)
            }
            PasswordResetButton(accountName: w.fullName) { try await API.resetWorkerPassword(w.id) }
            // The worker called: change the wallet frozen on an assignment the same day.
            Button("محفظة الأجر") { walletWorker = w }.buttonStyle(OutlineButtonStyle(color: Brand.primary))
        }
        .card()
    }

    private func load() async {
        do { workers = try await API.adminWorkers(verified: verified, search: search); error = nil }
        catch { workers = nil; self.error = error.localizedDescription }
    }

    private func act(_ w: AdminWorker, _ action: String) {
        busy = true
        Task {
            defer { busy = false }
            do {
                _ = try await API.verifyWorker(w.id, action: action)
                toast = action == "verify" ? "تم توثيق العامل" : "تم إيقاف العامل"
                await load()
            } catch let e as APIError where e.status == 403 {
                toast = "ليس لديك صلاحية إدارية"
            } catch {
                toast = error.localizedDescription
            }
        }
    }
}
