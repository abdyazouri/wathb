import SwiftUI

/// «أخطاء قراءة الردود»: what the apps could not read, as they reported it (backend audit/client_errors.py). Search by
/// the code a user sends («رمز الخطأ: I-3F9A2C»). Kept 30 days; no personal data.
struct AppErrorsView: View {
    @State private var rows: [AppErrorRow]?
    @State private var error: String?
    @State private var query = ""

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 10) {
                if let rows {
                    if rows.isEmpty { MessageView(message: query.isBlank ? "لا أخطاء مسجّلة في آخر ٣٠ يومًا." : "لا خطأ بهذا الرمز.") }
                    ForEach(rows) { e in
                        VStack(alignment: .leading, spacing: 4) {
                            HStack {
                                Text(e.code).font(.wathb(16, .bold)).environment(\.layoutDirection, .leftToRight)
                                Spacer()
                                StatusBadge(text: e.platform == "ios" ? "آيفون" : "أندرويد", color: Brand.primary)
                            }
                            Text(e.path).font(.wathb(13)).environment(\.layoutDirection, .leftToRight)
                                .frame(maxWidth: .infinity, alignment: .trailing)
                            Text("\(e.endpoint) · نسخة \(e.appVersion)").font(.wathb(12)).foregroundStyle(Brand.muted)
                                .environment(\.layoutDirection, .leftToRight).frame(maxWidth: .infinity, alignment: .trailing)
                            Text("\(e.count.arabic) مرة · آخرها \(ReserveFormat.moment(e.lastSeen))").font(.wathb(12)).foregroundStyle(Brand.muted)
                        }
                        .card()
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
        .searchable(text: $query, prompt: "رمز الخطأ")
        .onSubmit(of: .search) { Task { await load() } }
        .onChange(of: query) { _, v in if v.isEmpty { Task { await load() } } }
        .refreshable { await load() }
        .task { await load() }
        .navigationTitle("أخطاء قراءة الردود")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func load() async {
        do { rows = try await API.appErrors(code: query.trimmed); error = nil }
        catch { self.error = error.localizedDescription }
    }
}

struct AppErrorRow: Decodable, Identifiable, Hashable {
    let id: Int
    let code: String
    let path: String
    let endpoint: String
    let platform: String
    let appVersion: String
    let count: Int
    let firstSeen: String
    let lastSeen: String
}

extension API {
    static func appErrors(code: String) async throws -> [AppErrorRow] {
        try await APIClient.shared.get("admin/app-errors/", query: code.isEmpty ? [:] : ["code": code])
    }
}
