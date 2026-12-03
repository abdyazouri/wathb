import SwiftUI

/// «البلاغات» (android AdminReportsScreen): reports on job opportunities (from workers) and on
/// applicants (from businesses).
struct AdminReportsView: View {
    @State private var openOnly = true
    @State private var reports: [AdminReport]?
    @State private var error: String?
    @State private var busy = false
    @State private var toast: String?
    @State private var pending: Pending?
    @State private var resolveNote = ""

    struct Pending: Identifiable {
        let report: AdminReport
        let action: ReportAction
        var id: String { report.id + action.rawValue }
    }

    var body: some View {
        VStack(spacing: 0) {
            FilterChips(options: [(true, "المفتوحة"), (false, "الكل")], selection: $openOnly)
            ScrollView {
                LazyVStack(spacing: 10) {
                    if let reports {
                        if reports.isEmpty { MessageView(message: openOnly ? "لا توجد بلاغات مفتوحة" : "لا توجد بلاغات") }
                        ForEach(reports) { card($0) }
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
        .task(id: openOnly) { await load() }
        .navigationTitle("البلاغات")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
        .alert(pending.map { "\($0.action.label)؟" } ?? "",
               isPresented: Binding(get: { pending != nil }, set: { if !$0 { pending = nil } }),
               presenting: pending) { p in
            TextField("ملاحظة للسجل (اختياري)", text: $resolveNote)
            Button(p.action.label, role: p.action == .dismiss ? nil : .destructive) { resolve(p) }
            Button("تراجع", role: .cancel) {}
        } message: { p in
            Text(consequence(p))
        }
    }

    private func card(_ r: AdminReport) -> some View {
        let actions = ReportAction.offeredFor(status: r.status, targetType: r.targetType)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top) {
                Text(r.reasonDisplay ?? ReportRules.reasonLabel(r.reason)).font(.wathb(16, .medium))
                Spacer()
                StatusBadge(text: statusLabel(r), color: statusColor(r.status))
            }
            Text(ArabicFormat.date(r.createdAt)).font(.wathb(13)).foregroundStyle(Brand.muted)
            Text("المُبلِّغ: \(personLine(r.reporter))").font(.wathb(15))
            Text("المُبلَّغ عنه: \(personLine(r.target))").font(.wathb(15))
            if let job = r.job { Text("فرصة العمل: \(job.title)").font(.wathb(15)) }
            if let note = r.note, !note.isBlank {
                Text("«\(note)»").font(.wathb(15)).foregroundStyle(Brand.muted)
            }
            if r.blocked == true || r.isTest == true {
                HStack(spacing: 6) {
                    if r.blocked == true { StatusBadge(text: "اختار الحظر", color: Brand.error) }
                    if r.isTest == true { StatusBadge(text: "بيانات اختبار", color: Brand.muted) }
                }
            }
            if r.status != "OPEN" {
                if let done = r.resolutionAction.flatMap(ReportAction.init(rawValue:))?.label {
                    Text("الإجراء: \(done)" + (r.resolvedAt.map { " — \(ArabicFormat.date($0))" } ?? ""))
                        .font(.wathb(13)).foregroundStyle(Brand.muted)
                }
                if let note = r.resolutionNote, !note.isBlank {
                    Text("ملاحظة: \(note)").font(.wathb(13)).foregroundStyle(Brand.muted)
                }
            }
            if !actions.isEmpty {
                Divider().padding(.vertical, 4)
                ViewThatFits(in: .horizontal) {
                    // One row when the labels fit at their size, otherwise one under the other.
                    HStack(spacing: 8) { actionButtons(r, actions, fixed: true) }
                    VStack(spacing: 8) { actionButtons(r, actions, fixed: false) }
                }
            }
        }
        .card()
    }

    private func actionButtons(_ r: AdminReport, _ actions: [ReportAction], fixed: Bool) -> some View {
        ForEach(actions, id: \.self) { action in
            Button { resolveNote = ""; pending = Pending(report: r, action: action) } label: {
                Text(action.label).lineLimit(1).padding(.horizontal, 12)
            }
            .buttonStyle(OutlineButtonStyle(color: action == .dismiss ? Brand.primary : Brand.error))
            .fixedSize(horizontal: fixed, vertical: false)
            .disabled(busy)
        }
    }

    private func personLine(_ person: ReportPerson?) -> String {
        guard let person else { return "—" }
        let name: String
        if let n = person.name, !n.isBlank { name = n } else { name = person.phone?.localPhone ?? "—" }
        return "\(name) (\(ReportRules.roleLabel(person.role)))"
    }

    private func statusLabel(_ r: AdminReport) -> String {
        if let display = r.statusDisplay, !display.isBlank { return display }
        switch r.status {
        case "OPEN": return "مفتوح"
        case "ACTIONED": return "اتُّخذ إجراء"
        case "DISMISSED": return "مرفوض"
        default: return r.status
        }
    }

    private func statusColor(_ s: String) -> Color {
        switch s {
        case "OPEN": return Brand.secondary
        case "ACTIONED": return Brand.primary
        default: return Brand.muted
        }
    }

    private func consequence(_ p: Pending) -> String {
        let target = p.report.target
        let targetName = target?.name.flatMap { $0.isBlank ? nil : $0 } ?? ReportRules.roleLabel(target?.role)
        switch p.action {
        case .dismiss: return "يُغلق البلاغ دون أي إجراء على الحسابات."
        case .cancelJob: return "تُلغى فرصة العمل «\(p.report.job?.title ?? "")» ويُغلق البلاغ."
        case .suspendBusiness: return "يُوقف حساب المنشأة «\(targetName)» ويُغلق البلاغ."
        case .deactivateWorker: return "يُوقف حساب العامل «\(targetName)» ويُغلق البلاغ."
        }
    }

    private func load() async {
        do { reports = try await API.adminReports(openOnly: openOnly); error = nil }
        catch { reports = nil; self.error = error.localizedDescription }
    }

    private func resolve(_ p: Pending) {
        let note = resolveNote
        resolveNote = ""
        busy = true
        Task {
            defer { busy = false }
            do {
                _ = try await API.resolveReport(p.report.id, action: p.action.rawValue, note: note)
                toast = "تم تحديث البلاغ"
                await load()
            } catch let e as APIError where e.status == 403 {
                toast = "ليس لديك صلاحية إدارية"
            } catch {
                toast = error.localizedDescription
            }
        }
    }
}
