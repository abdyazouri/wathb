import SwiftUI

/// «أدوات الإدارة»: «المؤسسات والبرامج»، «صندوق وَثْب»، «الرصيد المحجوز»، «الاعتراضات»، «المطابقة الأسبوعية»، «مشاكل دفعات الدعم»، «إرسال إشعار»،
/// «الرسائل النصية»، «البلاغات» and «حسابي».
struct AdminToolsView: View {
    var body: some View {
        ScrollView {
            VStack(spacing: 10) {
                tool("المؤسسات والبرامج", "المؤسسات وأعضاؤها، والبرامج وتفويضها", "building.columns.fill") {
                    InstitutionsProgrammesView()
                }
                tool("صندوق وَثْب", "الحملات والتبرعات والتحويلات والأوعية", "banknote.fill") { FundHubView() }
                tool("القطاعات", "قطاعات فرص العمل: إضافة وتعديل وإيقاف", "square.grid.2x2.fill") { CategoriesView() }
                tool("أخطاء قراءة الردود", "ما لم تستطع التطبيقات قراءته من الخادم، بالرمز الذي يراه المستخدم",
                     "exclamationmark.triangle.fill") { AppErrorsView() }
                tool("الرصيد المحجوز", "الأجور المستحقة، وتحويلات المنشآت، والإعادات، ومطابقة الحسابات",
                     "lock.shield.fill") { ReserveHubView() }
                tool("الاعتراضات", "نزاعات الأجور، والأجور المتأخرة", "hammer.fill") { AdminDisputesView() }
                tool("المطابقة الأسبوعية", "ما لم يتطابق من الأجور ودفعات الدعم", "checklist") { ReconciliationView() }
                tool("مشاكل دفعات الدعم", "دفعات قالت المنشأة إنها لم تستلمها، وإغلاق بلاغاتها",
                     "exclamationmark.bubble.fill") { SupportPaymentIssuesView() }
                tool("إرسال إشعار", "إشعار على جوالات المختبرين أو العمال أو المنشآت", "bell.badge.fill") {
                    AdminAnnouncementView()
                }
                tool("الرسائل النصية", "الرصيد وتقارير التسليم، ورسالة تجريبية", "message.fill") { SmsView() }
                tool("البلاغات", "بلاغات العمال والمنشآت", "flag.fill") { AdminReportsView() }
                tool("حسابي", "الهاتف، الدخول بـ Face ID، تسجيل الخروج", "person.crop.circle.fill") {
                    AdminAccountView()
                }
            }
            .padding(16)
        }
        .background(Brand.background)
        .navigationTitle("أدوات الإدارة")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func tool<Destination: View>(_ title: String, _ subtitle: String, _ icon: String,
                                         @ViewBuilder destination: @escaping () -> Destination) -> some View {
        AdminToolRow(title: title, subtitle: subtitle, icon: icon, destination: destination)
    }
}

/// One row of «أدوات الإدارة» (and of its sub-hubs): icon, title, subtitle, chevron.
struct AdminToolRow<Destination: View>: View {
    let title: String
    let subtitle: String
    let icon: String
    @ViewBuilder let destination: () -> Destination

    var body: some View {
        NavigationLink(destination: destination) {
            HStack(spacing: 14) {
                Image(systemName: icon)
                    .font(.system(size: 18, weight: .semibold))
                    .foregroundStyle(Brand.primary)
                    .frame(width: 42, height: 42)
                    .background(Brand.successContainer, in: RoundedRectangle(cornerRadius: 12))
                VStack(alignment: .leading, spacing: 3) {
                    Text(title).font(.wathb(16, .medium)).foregroundStyle(.primary)
                    Text(subtitle).font(.wathb(13)).foregroundStyle(Brand.muted).multilineTextAlignment(.leading)
                }
                Spacer()
                Image(systemName: "chevron.left").font(.system(size: 13, weight: .semibold)).foregroundStyle(Brand.muted)
            }
            .card()
        }
        .buttonStyle(.plain)
    }
}

// MARK: - «إرسال إشعار»

enum AnnouncementAudience: String, CaseIterable, Identifiable {
    case testers = "TESTERS", workers = "WORKERS", businesses = "BUSINESSES", all = "ALL", phones = "PHONES"

    var id: String { rawValue }

    var label: String {
        switch self {
        case .testers: return "حسابات الاختبار"
        case .workers: return "كل العمال"
        case .businesses: return "كل المنشآت"
        case .all: return "الجميع"
        case .phones: return "أرقام محددة"
        }
    }

    var detail: String {
        switch self {
        case .testers: return "حسابات مراجعة Google والمختبرين"
        case .workers: return "كل حسابات العمال"
        case .businesses: return "كل حسابات المنشآت"
        case .all: return "كل العمال وكل المنشآت"
        case .phones: return "اكتب الأرقام، رقمًا في كل سطر"
        }
    }

    static func label(for raw: String) -> String { Self(rawValue: raw)?.label ?? raw }
}

/// The admin writes a title and text, picks who receives it, sees how many will, and sends. Each
/// recipient gets it on their phone and in «الإشعارات»; the apps need no update for it.
struct AdminAnnouncementView: View {
    static let titleLimit = 80
    static let bodyLimit = 500
    static let arabicDigits: [Character: Character] = Dictionary(uniqueKeysWithValues: zip("٠١٢٣٤٥٦٧٨٩", "0123456789"))

    @State private var title = ""
    @State private var text = ""
    @State private var audience: AnnouncementAudience = .testers
    @State private var phonesText = ""
    @State private var preview: AnnouncementPreview?
    @State private var previewError: String?
    @State private var history: [AnnouncementRecord]?
    @State private var confirming = false
    @State private var sending = false
    @State private var error: String?
    @State private var toast: String?
    @FocusState private var focused: Bool

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                composer
                recipientsCard
                sendCard
                historySection
            }
            .padding(16)
        }
        .scrollDismissesKeyboard(.interactively)
        .background(Brand.background)
        .navigationTitle("إرسال إشعار")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItemGroup(placement: .keyboard) {
                Spacer()
                Button("تم") { focused = false }
            }
        }
        .task { await loadHistory() }
        .task(id: previewKey) { await loadPreview() }
        .toast($toast)
        .alert("إرسال الإشعار؟", isPresented: $confirming) {
            Button("إرسال") { send() }
            Button("تراجع", role: .cancel) {}
        } message: {
            Text("سيصل «\(title.trimmed)» إلى \(recipientsText) (\(audience.label)). لا يمكن التراجع بعد الإرسال.")
        }
    }

    // MARK: Sections

    private var composer: some View {
        VStack(alignment: .leading, spacing: 12) {
            sectionTitle("الإشعار")
            VStack(alignment: .leading, spacing: 6) {
                fieldLabel("العنوان", count: title.count, limit: Self.titleLimit)
                TextField("مثال: نسخة جديدة من وَثْب", text: $title)
                    .font(.wathb(17))
                    .focused($focused)
                    .fieldBox()
                    .onChange(of: title) { _, new in if new.count > Self.titleLimit { title = String(new.prefix(Self.titleLimit)) } }
            }
            VStack(alignment: .leading, spacing: 6) {
                fieldLabel("النص", count: text.count, limit: Self.bodyLimit)
                TextEditor(text: $text)
                    .font(.wathb(16))
                    .focused($focused)
                    .scrollContentBackground(.hidden)
                    .frame(minHeight: 110)
                    .padding(8)
                    .background(Brand.field, in: RoundedRectangle(cornerRadius: 12))
                    .onChange(of: text) { _, new in if new.count > Self.bodyLimit { text = String(new.prefix(Self.bodyLimit)) } }
            }
            Note(text: "يظهر العنوان والنص كما تكتبهما، حتى على شاشة القفل. لا تكتب أرقام هواتف أو مبالغ تخص شخصًا.",
                 background: Brand.warningContainer)
        }
        .card()
    }

    private var recipientsCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            sectionTitle("المستلمون")
            ForEach(AnnouncementAudience.allCases) { option in
                Button { audience = option } label: { audienceRow(option) }.buttonStyle(.plain)
            }
            if audience == .phones {
                TextEditor(text: $phonesText)
                    .font(.wathb(16))
                    .keyboardType(.phonePad)
                    .focused($focused)
                    .scrollContentBackground(.hidden)
                    .environment(\.layoutDirection, .leftToRight)
                    .frame(minHeight: 90)
                    .padding(8)
                    .background(Brand.field, in: RoundedRectangle(cornerRadius: 12))
                    .overlay(alignment: .topTrailing) {
                        if phonesText.isEmpty {
                            Text("0599123456").font(.wathb(16)).foregroundStyle(Brand.muted.opacity(0.6)).padding(16)
                        }
                    }
            }
        }
        .card()
    }

    private func audienceRow(_ option: AnnouncementAudience) -> some View {
        let selected = option == audience
        return HStack(spacing: 12) {
            Image(systemName: selected ? "largecircle.fill.circle" : "circle")
                .font(.system(size: 20))
                .foregroundStyle(selected ? Brand.primary : Brand.muted)
            VStack(alignment: .leading, spacing: 2) {
                Text(option.label).font(.wathb(15, selected ? .bold : .regular))
                Text(option.detail).font(.wathb(12)).foregroundStyle(Brand.muted)
            }
            Spacer()
        }
        .padding(.vertical, 8).padding(.horizontal, 12)
        .background(selected ? Brand.successContainer : .clear, in: RoundedRectangle(cornerRadius: 12))
        .contentShape(Rectangle())
    }

    private var sendCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                Image(systemName: "person.2.wave.2.fill").foregroundStyle(Brand.primary)
                if let preview {
                    Text("سيصل إلى \(recipientsText)").font(.wathb(16, .bold))
                    if preview.recipients == 0 {
                        Text("— لا أحد").font(.wathb(14)).foregroundStyle(Brand.error)
                    }
                } else if let previewError {
                    Text(previewError).font(.wathb(14)).foregroundStyle(Brand.error)
                } else {
                    ProgressView().controlSize(.small)
                }
                Spacer()
            }
            if let unknown = preview?.unknownPhones, !unknown.isEmpty {
                Note(text: "أرقام غير مسجّلة لعامل أو منشأة، لن يصلها: " + unknown.joined(separator: "، "),
                     background: Brand.errorContainer)
            }
            Text("يصل على الجوال لمن سمح بالإشعارات، ويبقى في «الإشعارات» داخل التطبيق.")
                .font(.wathb(12)).foregroundStyle(Brand.muted)
            if let error { Text(error).font(.wathb(14)).foregroundStyle(Brand.error) }
            LoadingButton(title: "إرسال الإشعار", loading: sending) { focused = false; confirming = true }
                .disabled(!canSend)
        }
        .card()
    }

    private var historySection: some View {
        VStack(alignment: .leading, spacing: 10) {
            sectionTitle("آخر الإشعارات").padding(.top, 4)
            if let history {
                if history.isEmpty {
                    Text("لم يُرسل أي إشعار بعد.").font(.wathb(14)).foregroundStyle(Brand.muted)
                }
                ForEach(history) { record in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(alignment: .top) {
                            Text(record.title).font(.wathb(15, .bold))
                            Spacer()
                            StatusBadge(text: AnnouncementAudience.label(for: record.audience), color: Brand.primary)
                        }
                        Text(record.body).font(.wathb(14)).foregroundStyle(Brand.muted).lineLimit(4)
                        Text("\(ArabicFormat.date(record.sentAt)) · \(record.recipients.arabic) مستلم")
                            .font(.wathb(12)).foregroundStyle(Brand.muted)
                    }
                    .card()
                }
            } else {
                ProgressView().frame(maxWidth: .infinity).padding()
            }
        }
    }

    private func sectionTitle(_ text: String) -> some View {
        Text(text).font(.wathb(17, .bold))
    }

    private func fieldLabel(_ label: String, count: Int, limit: Int) -> some View {
        HStack {
            Text(label).font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
            Spacer()
            Text("\(count.arabic)/\(limit.arabic)").font(.wathb(12))
                .foregroundStyle(count >= limit ? Brand.error : Brand.muted)
        }
    }

    // MARK: Logic

    /// The numbers typed for «أرقام محددة»: one per line (commas and spaces also separate them).
    private var phones: [String] {
        guard audience == .phones else { return [] }
        let western = String(phonesText.map { Self.arabicDigits[$0] ?? $0 })
        return western.components(separatedBy: CharacterSet(charactersIn: ",،;\n ").union(.whitespaces))
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
    }

    private var previewKey: String { audience.rawValue + "|" + phones.joined(separator: ",") }

    private var recipientsText: String {
        guard let n = preview?.recipients else { return "…" }
        return n == 1 ? "شخص واحد" : "\(n.arabic) شخص"
    }

    private var canSend: Bool {
        !title.isBlank && !text.isBlank && (preview?.recipients ?? 0) > 0 && !sending
    }

    private func request(preview: Bool) -> AnnouncementRequest {
        AnnouncementRequest(title: title.trimmed, body: text.trimmed, audience: audience.rawValue,
                            phones: phones, preview: preview)
    }

    private func loadPreview() async {
        if audience == .phones && phones.isEmpty {
            preview = AnnouncementPreview(recipients: 0, unknownPhones: [])
            previewError = nil
            return
        }
        preview = nil
        try? await Task.sleep(for: .milliseconds(400))  // while typing numbers
        guard !Task.isCancelled else { return }
        do {
            preview = try await API.previewAnnouncement(request(preview: true))
            previewError = nil
        } catch {
            guard !Task.isCancelled else { return }
            previewError = error.localizedDescription
        }
    }

    private func loadHistory() async {
        history = (try? await API.announcements()) ?? history ?? []
    }

    private func send() {
        sending = true
        error = nil
        Task {
            defer { sending = false }
            do {
                let result = try await API.sendAnnouncement(request(preview: false))
                toast = result.sent == 1 ? "أُرسل الإشعار إلى شخص واحد" : "أُرسل الإشعار إلى \(result.sent.arabic) شخص"
                title = ""
                text = ""
                await loadHistory()
            } catch let e as APIError where e.status == 403 {
                error = "ليس لديك صلاحية إدارية"
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}
