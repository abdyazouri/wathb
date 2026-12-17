import SwiftUI

/// «القطاعات»: the sectors of work opportunities, managed here (backend jobs/admin_categories.py). A stopped sector
/// leaves every new choice (opportunities, programmes, a business's sector, donors) and old records keep showing it;
/// only a sector nothing uses can be deleted. Every change is in the audit log.
struct CategoriesView: View {
    @State private var rows: [CategoryRow]?
    @State private var error: String?
    @State private var toast: String?
    @State private var editing: CategoryRow?
    @State private var adding = false
    @State private var deleting: CategoryRow?

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 10) {
                Note(text: "القطاع الموقوف لا يظهر في أي اختيار جديد، ويبقى ظاهرًا في السجلات القديمة. لا يُحذف إلا قطاع لم يُستعمل.",
                     background: Brand.note)
                if let rows {
                    ForEach(rows) { card($0) }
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
        .navigationTitle("القطاعات")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { adding = true } label: { Label("قطاع جديد", systemImage: "plus") }
            }
        }
        .toast($toast)
        .sheet(isPresented: $adding) {
            CategoryForm(title: "قطاع جديد", row: nil) { body in
                _ = try await API.addCategory(body)
                toast = "أُضيف القطاع"
                await reload()
            }
        }
        .sheet(item: $editing) { row in
            CategoryForm(title: "تعديل القطاع", row: row) { body in
                _ = try await API.updateCategory(row.id, body)
                toast = "حُفظ القطاع"
                await reload()
            }
        }
        .alert("حذف القطاع؟", isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }),
               presenting: deleting) { row in
            Button("حذف", role: .destructive) { delete(row) }
            Button("إلغاء", role: .cancel) {}
        } message: { row in
            Text("«\(row.nameAr)» لم يُستعمل في أي سجل، فيُحذف نهائيًا.")
        }
    }

    private func card(_ c: CategoryRow) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(c.nameAr).font(.wathb(16, .medium))
                    Text(c.nameEn).font(.wathb(13)).foregroundStyle(Brand.muted).environment(\.layoutDirection, .leftToRight)
                }
                Spacer()
                StatusBadge(text: c.active ? "مفعّل" : "موقوف", color: c.active ? Brand.tertiary : Brand.muted)
            }
            Text("الترتيب \(c.sortOrder.arabic) · \(c.code)").font(.wathb(12)).foregroundStyle(Brand.muted)
            Text(c.usageDisplay.isEmpty ? "غير مستعمل بعد" : "مستعمل في: \(c.usageDisplay)")
                .font(.wathb(12)).foregroundStyle(Brand.muted)
            HStack(spacing: 8) {
                Button("تعديل") { editing = c }.buttonStyle(OutlineButtonStyle())
                if c.canStop {
                    Button(c.active ? "إيقاف" : "إعادة التفعيل") { setActive(c, !c.active) }.buttonStyle(OutlineButtonStyle())
                }
                if c.canDelete {
                    Button("حذف") { deleting = c }.buttonStyle(OutlineButtonStyle(color: Brand.error))
                }
            }
        }
        .card()
    }

    private func load() async {
        do { rows = try await API.categories(); error = nil }
        catch { if rows == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }

    /// The list here, and the app's choices everywhere else (app/rules/).
    private func reload() async {
        await load()
        await AppRules.refresh()
    }

    private func setActive(_ c: CategoryRow, _ active: Bool) {
        Task {
            do {
                _ = try await API.updateCategory(c.id, CategoryBody(active: active))
                toast = active ? "أُعيد تفعيل القطاع" : "أُوقف القطاع"
                await reload()
            } catch { toast = error.localizedDescription }
        }
    }

    private func delete(_ c: CategoryRow) {
        Task {
            do {
                try await API.deleteCategory(c.id)
                toast = "حُذف القطاع"
                await reload()
            } catch { toast = error.localizedDescription }  // in use: the server says to stop it instead
        }
    }
}

struct CategoryForm: View {
    let title: String
    let row: CategoryRow?
    let onSave: (CategoryBody) async throws -> Void
    @State private var nameAr = ""
    @State private var nameEn = ""
    @State private var keywords = ""
    @State private var order = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    FormField(label: "الاسم بالعربية", text: $nameAr)
                    FormField(label: "الاسم بالإنجليزية (يظهر للمتبرعين)", text: $nameEn)
                    FormField(label: "كلمات إضافية لمطابقة اختيار المتبرع (اختيارية، مفصولة بفواصل)", text: $keywords)
                    FormField(label: "الترتيب", text: $order, keyboard: .numberPad, arabicDigits: true)
                    if let row { Text("الرمز: \(row.code) (لا يتغيّر)").font(.wathb(12)).foregroundStyle(Brand.muted) }
                    FieldError(text: error)
                    LoadingButton(title: "حفظ", loading: busy, action: save).disabled(nameAr.isBlank || nameEn.isBlank)
                }
                .padding(20)
            }
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
            .onAppear {
                guard let row, nameAr.isEmpty else { return }
                nameAr = row.nameAr; nameEn = row.nameEn; keywords = row.keywords; order = row.sortOrder.arabic
            }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.large])
    }

    private func save() {
        busy = true
        Task {
            defer { busy = false }
            do {
                try await onSave(CategoryBody(nameAr: nameAr.trimmed, nameEn: nameEn.trimmed, keywords: keywords.trimmed,
                                              sortOrder: Int(order.asciiDigits)))
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}

struct CategoryRow: Decodable, Identifiable, Hashable {
    let id: Int
    let code: String
    let nameAr: String
    let nameEn: String
    let keywords: String
    let sortOrder: Int
    let active: Bool
    let usageDisplay: String
    let canDelete: Bool
    let canStop: Bool
}

struct CategoryBody: Encodable {
    var nameAr: String? = nil
    var nameEn: String? = nil
    var keywords: String? = nil
    var sortOrder: Int? = nil
    var active: Bool? = nil
}

extension API {
    static func categories() async throws -> [CategoryRow] { try await APIClient.shared.get("admin/categories/") }

    static func addCategory(_ body: CategoryBody) async throws -> CategoryRow {
        try await APIClient.shared.post("admin/categories/", body)
    }

    static func updateCategory(_ id: Int, _ body: CategoryBody) async throws -> CategoryRow {
        try await APIClient.shared.patch("admin/categories/\(id)/", body)
    }

    static func deleteCategory(_ id: Int) async throws { try await APIClient.shared.delete("admin/categories/\(id)/") }
}
