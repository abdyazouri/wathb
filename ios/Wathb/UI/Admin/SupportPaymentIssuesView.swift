import SwiftUI

/// «مشاكل دفعات الدعم»: support payments a business said it did not receive («لم أستلمها»), from
/// GET admin/support-payments/ (backend programmes/api.py). The admin talks to both sides, then closes the report with
/// a note; the payment record itself does not change.
struct SupportPaymentIssuesView: View {
    @State private var rows: [SupportPaymentIssue]?
    @State private var error: String?
    @State private var toast: String?
    @State private var resolving: SupportPaymentIssue?

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 10) {
                if let rows {
                    let groups = SupportPaymentIssueRules.grouped(rows)
                    if rows.isEmpty { MessageView(message: SupportPaymentIssueRules.emptyMessage) }
                    if !groups.open.isEmpty {
                        header(SupportPaymentIssueRules.openHeader, color: Brand.error)
                        ForEach(groups.open) { card($0) }
                    }
                    if !groups.resolved.isEmpty {
                        header(SupportPaymentIssueRules.resolvedHeader).padding(.top, groups.open.isEmpty ? 0 : 8)
                        ForEach(groups.resolved) { card($0) }
                    }
                } else if let error {
                    MessageView(message: error, isError: true) { Task { await load() } }
                } else {
                    WakingLoadingView()
                }
            }
            .padding(16)
        }
        .background(Brand.background)
        .refreshable { await load() }
        .task { await load() }
        .navigationTitle("مشاكل دفعات الدعم")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
        .sheet(item: $resolving) { issue in
            NotesSheet(title: SupportPaymentIssueRules.confirmTitle, message: SupportPaymentIssueRules.confirmMessage,
                       subtitle: SupportPaymentIssueRules.confirmSubtitle(issue)) { _, notes in
                do {
                    let result = try await API.resolveSupportPaymentIssue(issue.id, notes: notes)
                    rows = rows.map { SupportPaymentIssueRules.resolving($0, id: result.id, at: result.resolvedAt, notes: notes) }
                    toast = SupportPaymentIssueRules.resolvedToast
                } catch {
                    await load()  // e.g. 409 «حُلّ هذا البند من قبل.»: take the server's state
                    throw error
                }
            }
        }
    }

    private func header(_ text: String, color: Color = .primary) -> some View {
        Text(text).font(.wathb(17, .bold)).foregroundStyle(color)
    }

    private func card(_ i: SupportPaymentIssue) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top) {
                Text(i.business).font(.wathb(16, .bold))
                Spacer(minLength: 8)
                StatusBadge(text: SupportPaymentIssueRules.badge(i), color: i.isOpen ? Brand.error : Brand.primary)
            }
            Text(SupportPaymentIssueRules.programmeLine(i)).font(.wathb(14))
            Text(i.amountDisplay.arabicAmount).font(.wathb(18, .bold)).foregroundStyle(i.isOpen ? Brand.error : Brand.primary)
            Text(SupportPaymentIssueRules.weekLine(i)).font(.wathb(13)).foregroundStyle(Brand.muted)
            if let reference = i.reference, !reference.isBlank {
                Text("رقم المرجع: \(reference)").font(.wathb(13)).foregroundStyle(Brand.muted)
            }
            Text(SupportPaymentIssueRules.reportedLine(i)).font(.wathb(13)).foregroundStyle(Brand.muted)
            if i.isOpen {
                Button("إغلاق البلاغ") { resolving = i }.buttonStyle(PrimaryButtonStyle()).padding(.top, 4)
            } else {
                Text(SupportPaymentIssueRules.closedLine(i)).font(.wathb(13)).foregroundStyle(Brand.muted)
                if !i.resolutionNotes.isBlank {
                    Note(text: "ملاحظة الإغلاق: \(i.resolutionNotes)", background: Brand.successContainer)
                }
            }
        }
        .card()
    }

    private func load() async {
        do { rows = try await API.supportPaymentIssues(); error = nil }
        catch { if rows == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }
}

/// One «لم أستلمها» report: the business's support payment (programmes/api.py payment_json) with the business and
/// the admin's closing.
struct SupportPaymentIssue: Decodable, Identifiable, Hashable {
    let id: String
    let business: String
    let institution: String
    let programme: String?
    let weekNumber: Int
    let weekStart: String
    let weekEnd: String
    /// agorot
    let amount: Int
    let amountDisplay: String
    let reference: String?
    let recordedAt: String
    /// When the business pressed «لم أستلمها».
    let respondedAt: String?
    var resolvedAt: String?
    var resolutionNotes: String

    var isOpen: Bool { resolvedAt == nil }
}

struct SupportPaymentIssueResolved: Decodable {
    let id: String
    let resolvedAt: String
}

/// The words and order of «مشاكل دفعات الدعم» (android SupportPaymentIssueRules).
enum SupportPaymentIssueRules {
    static let emptyMessage = "لا توجد بلاغات «لم أستلمها» عن دفعات الدعم."
    static let openHeader = "بلاغات مفتوحة"
    static let resolvedHeader = "بلاغات أُغلقت"
    static let confirmTitle = "إغلاق البلاغ"
    static let confirmMessage = "اكتب ما انتهى إليه تواصلك مع المنشأة والمؤسسة. هذا يُغلق البلاغ فقط، ولا يغيّر سجل الدفعة "
        + "نفسها: مبلغها ورقم مرجعها يبقيان كما سجّلتهما المؤسسة."
    static let resolvedToast = "أُغلق البلاغ، وبقي سجل الدفعة كما هو"

    /// Open reports first (as the server sends them), then the closed ones, the latest closed first.
    static func grouped(_ rows: [SupportPaymentIssue]) -> (open: [SupportPaymentIssue], resolved: [SupportPaymentIssue]) {
        (rows.filter(\.isOpen),
         rows.filter { !$0.isOpen }.sorted { moment($0.resolvedAt) > moment($1.resolvedAt) })
    }

    /// The row after its report was closed (moves it to «بلاغات أُغلقت»).
    static func resolving(_ rows: [SupportPaymentIssue], id: String, at: String, notes: String) -> [SupportPaymentIssue] {
        rows.map { row in
            guard row.id == id else { return row }
            var closed = row
            closed.resolvedAt = at
            closed.resolutionNotes = notes
            return closed
        }
    }

    static func badge(_ i: SupportPaymentIssue) -> String { i.isOpen ? "مفتوح" : "أُغلق" }

    static func programmeLine(_ i: SupportPaymentIssue) -> String {
        guard let programme = i.programme, !programme.isBlank else { return i.institution }
        return "\(programme) · \(i.institution)"
    }

    static func weekLine(_ i: SupportPaymentIssue) -> String {
        "الأسبوع \(i.weekNumber.arabic) · \(ArabicFormat.date(i.weekStart)) – \(ArabicFormat.date(i.weekEnd))"
    }

    static func reportedLine(_ i: SupportPaymentIssue) -> String {
        "أبلغت المنشأة: \(ReserveFormat.moment(i.respondedAt ?? i.recordedAt))"
    }

    static func closedLine(_ i: SupportPaymentIssue) -> String { "أُغلق: \(ReserveFormat.moment(i.resolvedAt))" }

    static func confirmSubtitle(_ i: SupportPaymentIssue) -> String {
        "\(i.business) — \(i.amountDisplay.arabicAmount)"
    }

    private static func moment(_ iso: String?) -> Date {
        iso.flatMap { ISO8601DateFormatter.flexible($0) } ?? .distantPast
    }
}

extension API {
    /// «لم أستلمها» reports, open and closed.
    static func supportPaymentIssues() async throws -> [SupportPaymentIssue] {
        try await APIClient.shared.get("admin/support-payments/")
    }

    /// Closes a report (400 without notes, 409 once closed); the payment itself does not change.
    static func resolveSupportPaymentIssue(_ id: String, notes: String) async throws -> SupportPaymentIssueResolved {
        try await APIClient.shared.post("admin/support-payments/\(id)/resolve/", NotesRequest(notes: notes))
    }
}
