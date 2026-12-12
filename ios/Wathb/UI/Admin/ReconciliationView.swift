import SwiftUI

/// «المطابقة الأسبوعية» (backend reporting/reconciliation.py): per week, what does not match yet. «لم يصلني» on a
/// daily payment is settled from «الدفع اليومي» («تم الحل»).
struct ReconciliationView: View {
    @State private var week = Date()
    @State private var report: ReconciliationReport?
    @State private var error: String?
    @State private var file: ReconciliationFile?
    @State private var downloading = false
    @State private var toast: String?

    struct ReconciliationFile: Identifiable {
        let url: URL
        var id: URL { url }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                weekBar
                if let report {
                    Text("الأجر غير المؤكد بعد \(report.thresholds.wageHours.arabic) ساعة، والدعم غير المؤكد بعد \(report.thresholds.supportDays.arabic) أيام.")
                        .font(.wathb(13)).foregroundStyle(Brand.muted)
                    if report.total == 0 { Note(text: "كل شيء متطابق في هذا الأسبوع.", background: Brand.successContainer) }
                    ForEach(ReconciliationReport.order, id: \.self) { key in
                        let items = report.sections[key] ?? []
                        if !items.isEmpty {
                            SectionHeading(title: "\(ReconciliationReport.title(key)) (\(items.count.arabic))")
                            ForEach(items) { itemCard($0) }
                        }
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
        .navigationTitle("المطابقة الأسبوعية")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { download() } label: { Label("CSV", systemImage: "square.and.arrow.down") }.disabled(downloading)
            }
        }
        .sheet(item: $file) { file in
            ShareLink(item: file.url) { Label("مشاركة الملف", systemImage: "square.and.arrow.up") }
                .buttonStyle(PrimaryButtonStyle())
                .padding(24)
                .presentationDetents([.height(140)])
        }
        .task(id: APIDate.string(week)) { await load() }
        .toast($toast)
    }

    private var weekBar: some View {
        HStack {
            Button { week = week.addingTimeInterval(-7 * 86_400) } label: { Label("السابق", systemImage: "chevron.right") }
            Spacer()
            if let report {
                Text("\(ArabicFormat.date(report.weekStart)) – \(ArabicFormat.date(report.weekEnd))").font(.wathb(15, .medium))
            }
            Spacer()
            Button { week = week.addingTimeInterval(7 * 86_400) } label: { Label("التالي", systemImage: "chevron.left") }
                .disabled(week.addingTimeInterval(7 * 86_400) > Date())
        }
        .font(.wathb(14))
    }

    private func itemCard(_ item: ReconciliationItem) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .top) {
                Text(item.business?.name ?? "—").font(.wathb(16, .medium))
                Spacer()
                Text(item.amountDisplay ?? "").font(.wathb(15, .bold)).foregroundStyle(Brand.primary)
            }
            if !item.programme.isEmpty { Text(item.programme).font(.wathb(13)).foregroundStyle(Brand.muted) }
            if let worker = item.workerName, !worker.isEmpty {
                Text("العامل: \(worker)").font(.wathb(13)).foregroundStyle(Brand.muted)
            }
            Text(item.line).font(.wathb(13)).foregroundStyle(Brand.muted)
            if !item.reference.isEmpty {
                Text("الرقم: \(item.reference)").font(.wathb(13)).environment(\.layoutDirection, .leftToRight)
                    .frame(maxWidth: .infinity, alignment: .trailing)
            }
        }
        .card()
    }

    private func load() async {
        do { report = try await API.reconciliation(week: APIDate.string(week)); error = nil }
        catch { if report == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }

    /// The CSV goes to a temporary file to share.
    private func download() {
        downloading = true
        Task {
            defer { downloading = false }
            do {
                let data = try await API.reconciliationFile(week: APIDate.string(week))
                let url = FileManager.default.temporaryDirectory.appendingPathComponent("wathb-reconciliation.csv")
                try data.write(to: url, options: .atomic)
                file = ReconciliationFile(url: url)
            } catch { toast = error.localizedDescription }
        }
    }
}

struct ReconciliationReport: Decodable {
    struct Thresholds: Decodable { let wageHours: Int; let supportDays: Int }
    let weekStart: String
    let weekEnd: String
    let thresholds: Thresholds
    let counts: [String: Int]
    let sections: [String: [ReconciliationItem]]

    var total: Int { counts.values.reduce(0, +) }

    static let order = ["wages_unconfirmed", "wages_disputed", "duplicate_references", "fund_unconfirmed",
                        "fund_not_received", "wathb_unconfirmed", "wathb_not_received", "institution_unconfirmed",
                        "institution_not_received", "programme_returns_due"]

    static func title(_ key: String) -> String {
        switch key {
        case "wages_unconfirmed": return "أجور أُعلن دفعها ولم يؤكدها العامل"
        case "wages_disputed": return "أجور عليها اعتراض"
        case "duplicate_references": return "رقم عملية مستعمل أكثر من مرة"
        case "fund_unconfirmed": return "دعم الصندوق: لم تؤكده المنشأة"
        case "fund_not_received": return "دعم الصندوق: «لم يصلني»"
        case "institution_unconfirmed": return "دعم المؤسسات: لم تؤكده المنشأة"
        case "institution_not_received": return "دعم المؤسسات: «لم يصلني»"
        case "wathb_unconfirmed": return "وَثْب يدفع عنكم: لم تؤكده المنشأة"
        case "wathb_not_received": return "وَثْب يدفع عنكم: «لم يصلني»"
        case "programme_returns_due": return "أرصدة برامج تنتظر الإعادة إلى المؤسسة"
        default: return key
        }
    }
}

struct ReconciliationItem: Decodable, Identifiable {
    struct Business: Decodable { let id: Int; let name: String }
    let section: String
    let id: String
    let date: String?
    let business: Business?
    let programme: String
    let amount: Int
    let amountDisplay: String?
    let status: String
    let waitingHours: Int?
    let reference: String
    let detail: String
    let workerName: String?

    /// «١٠ ديسمبر · منذ ٣٠ ساعة · …».
    var line: String {
        var parts: [String] = []
        if let date { parts.append(ArabicFormat.date(date)) }
        if let hours = waitingHours {
            parts.append(hours >= 48 ? "منذ \((hours / 24).arabic) أيام" : "منذ \(hours.arabic) ساعة")
        }
        if !detail.isEmpty, section != "duplicate_references" { parts.append(detail) }
        if section == "programme_returns_due" { parts.append(status == "overdue" ? "فات الموعد" : "قبل الموعد") }
        if section == "duplicate_references" { parts.append(status.replacingOccurrences(of: " uses", with: " استعمالات")) }
        return parts.joined(separator: " · ")
    }
}
