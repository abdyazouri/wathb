import SwiftUI

// Reports and blocks (android data/moderation/ModerationRules.kt, ui/components/ReportDialogs.kt,
// ui/screens/BlockedListScreen.kt). Same texts as the Android app.

enum ReportRules {
    static let noteMaxLength = 500

    /// The server's fixed list, in its order.
    static let reasons: [(value: String, label: String)] = [
        ("OFFENSIVE", "محتوى مسيء أو غير لائق"),
        ("FAKE_OR_SCAM", "فرصة وهمية أو احتيال"),
        ("TERMS_MISMATCH", "شروط أو أجر يخالف ما اتُّفق عليه"),
        ("HARASSMENT", "تحرّش أو سلوك مسيء"),
        ("OTHER", "أخرى"),
    ]

    static let received = "وصل بلاغك، وسيراجعه فريق وَثْب."

    /// What blocking a business means, for the worker («حظر هذه المنشأة؟»).
    static let blockBusinessExplanation =
        "لن ترى بعد الآن فرص العمل من هذه المنشأة، ولن ترى هي طلباتك.\n" +
        "ستُسحب طلباتك المفتوحة لديها، ويُرفض أي عرض عمل منها ما زال بانتظار ردّك.\n" +
        "المهام التي اتُّفق عليها والأجور تبقى كما هي.\n" +
        "يمكنك إلغاء الحظر من «حسابي ← المحظورون»."

    /// What blocking a worker means, for the business (under «لا أريد طلبات من هذا العامل»).
    static let blockWorkerExplanation =
        "لن يرى هذا العامل فرص العمل التي تنشرها، ولن ترى طلباته. تُرفض طلباته المفتوحة ويُسحب أي عرض عمل " +
        "أرسلته له ولم يردّ عليه بعد. المهام التي اتُّفق عليها والأجور تبقى كما هي. " +
        "يمكنك إلغاء الحظر من «حسابي ← المحظورون»."

    static func reasonLabel(_ value: String) -> String {
        reasons.first { $0.value == value }?.label ?? value
    }

    static func roleLabel(_ role: String?) -> String {
        switch role {
        case "BUSINESS": return "منشأة"
        case "WORKER": return "عامل"
        case "ADMIN": return "إدارة"
        default: return "—"
        }
    }
}

/// What the admin can do with a report (POST admin/reports/{id}/resolve/).
enum ReportAction: String, CaseIterable {
    case dismiss = "dismiss"
    case cancelJob = "cancel_job"
    case suspendBusiness = "suspend_business"
    case deactivateWorker = "deactivate_worker"

    var label: String {
        switch self {
        case .dismiss: return "رفض البلاغ"
        case .cancelJob: return "إلغاء الفرصة"
        case .suspendBusiness: return "إيقاف المنشأة"
        case .deactivateWorker: return "إيقاف العامل"
        }
    }

    /// Only an open report has actions; the job and business ones for a JOB report, the worker one for a WORKER report.
    static func offeredFor(status: String, targetType: String) -> [ReportAction] {
        guard status == "OPEN" else { return [] }
        switch targetType {
        case "JOB": return [.dismiss, .cancelJob, .suspendBusiness]
        case "WORKER": return [.dismiss, .deactivateWorker]
        default: return [.dismiss]
        }
    }
}

extension Notification.Name {
    /// A worker blocked a business: the jobs list reloads so its opportunities disappear.
    static let businessBlocked = Notification.Name("wathb.businessBlocked")
}

// MARK: - Report sheet

/// «إبلاغ عن هذه الفرصة» / «إبلاغ عن هذا العامل»: one of the reasons (required), an optional note
/// and, for a business, «لا أريد طلبات من هذا العامل». Errors stay on the sheet; it closes once sent.
struct ReportSheet: View {
    let title: String
    var offerBlock = false
    let onSend: (_ reason: String, _ note: String, _ block: Bool) async throws -> Void
    @State private var reason: String?
    @State private var note = ""
    @State private var block = false
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    VStack(alignment: .leading, spacing: 0) {
                        ForEach(ReportRules.reasons, id: \.value) { option in
                            reasonRow(option.value, option.label)
                        }
                    }

                    VStack(alignment: .leading, spacing: 6) {
                        Text("ملاحظة (اختياري)").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
                        TextField("", text: $note, axis: .vertical)
                            .font(.wathb(17)).lineLimit(2...4)
                            .padding(.vertical, 12).fieldBox()
                        Text("\(note.count.arabic) / \(ReportRules.noteMaxLength.arabic)")
                            .font(.wathb(12)).foregroundStyle(Brand.muted)
                            .frame(maxWidth: .infinity, alignment: .trailing)
                    }
                    .onChange(of: note) { _, new in
                        if new.count > ReportRules.noteMaxLength { note = String(new.prefix(ReportRules.noteMaxLength)) }
                    }

                    if offerBlock {
                        Toggle("لا أريد طلبات من هذا العامل", isOn: $block)
                            .font(.wathb(16)).tint(Brand.primary)
                        if block {
                            Text(ReportRules.blockWorkerExplanation).font(.wathb(13)).foregroundStyle(Brand.muted)
                        }
                    }

                    if let error { Text(error).font(.wathb(14)).foregroundStyle(Brand.error) }

                    LoadingButton(title: "إرسال البلاغ", loading: busy, action: send)
                        .disabled(reason == nil)
                        .padding(.top, 4)
                }
                .padding(20)
                .disabled(busy)
            }
            .scrollDismissesKeyboard(.interactively)
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() }.disabled(busy) }
            }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .interactiveDismissDisabled(busy)
    }

    private func reasonRow(_ value: String, _ label: String) -> some View {
        let selected = reason == value
        return Button { reason = value } label: {
            HStack(spacing: 10) {
                Image(systemName: selected ? "largecircle.fill.circle" : "circle")
                    .font(.title3)
                    .foregroundStyle(selected ? Brand.primary : Brand.muted)
                Text(label).font(.wathb(16)).foregroundStyle(.primary).multilineTextAlignment(.leading)
                Spacer(minLength: 0)
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private func send() {
        guard let reason else { return }
        busy = true
        error = nil
        Task {
            defer { busy = false }
            do {
                try await onSend(reason, note, offerBlock && block)
                dismiss()
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}

// MARK: - «المحظورون»

/// «حسابي ← المحظورون»: the businesses (for a worker) or workers (for a business) I blocked.
struct BlockedListView: View {
    @State private var blocks: [BlockRow]?
    @State private var error: String?
    @State private var busy = false
    @State private var toast: String?
    @State private var confirm: BlockRow?

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 10) {
                if let blocks {
                    if blocks.isEmpty { MessageView(message: "لا يوجد أحد في قائمة المحظورين.") }
                    ForEach(blocks) { row($0) }
                } else if let error {
                    MessageView(message: error, isError: true) { Task { await load() } }
                } else {
                    LoadingView().frame(height: 300)
                }
            }
            .padding(16)
        }
        .background(Brand.background)
        .refreshable { await load() }
        .task { await load() }
        .navigationTitle("المحظورون")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
        .alert(confirm.map { "إلغاء حظر \(Self.displayName($0))؟" } ?? "",
               isPresented: Binding(get: { confirm != nil }, set: { if !$0 { confirm = nil } }),
               presenting: confirm) { block in
            Button("إلغاء الحظر") { unblock(block) }
            Button("تراجع", role: .cancel) {}
        } message: { block in
            Text(block.role == "BUSINESS"
                 ? "ستظهر لك فرص العمل من هذه المنشأة من جديد، وستتمكن هي من رؤية طلباتك."
                 : "سيرى هذا العامل فرص العمل التي تنشرها من جديد، وستظهر لك طلباته.")
        }
    }

    static func displayName(_ block: BlockRow) -> String {
        if let name = block.name, !name.isBlank { return name }
        return ReportRules.roleLabel(block.role)
    }

    private func row(_ block: BlockRow) -> some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 2) {
                Text(Self.displayName(block)).font(.wathb(16, .medium))
                Text("محظور منذ \(ArabicFormat.date(block.createdAt))").font(.wathb(13)).foregroundStyle(Brand.muted)
            }
            Spacer(minLength: 0)
            Button("إلغاء الحظر") { confirm = block }
                .buttonStyle(OutlineButtonStyle())
                .frame(width: 120)
                .disabled(busy)
        }
        .card()
    }

    private func load() async {
        do { blocks = try await API.blocks(); error = nil }
        catch { if blocks == nil { self.error = error.localizedDescription } }
    }

    private func unblock(_ block: BlockRow) {
        busy = true
        Task {
            defer { busy = false }
            do {
                try await API.unblock(block.id)
                toast = "تم إلغاء الحظر"
                await load()
            } catch {
                toast = error.localizedDescription
            }
        }
    }
}
