import SwiftUI

/// «البرامج»: every programme with its stage (from the API), institution and category, and «برنامج جديد».
struct ProgrammesView: View {
    @State private var rows: [ProgrammeInfo]?
    @State private var error: String?
    @State private var creating = false
    @State private var toast: String?

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 8) {
                if let rows {
                    if rows.isEmpty { MessageView(message: "لا برامج بعد. أنشئ أول برنامج.") }
                    ForEach(rows) { p in
                        NavigationLink { ProgrammeDetailView(id: p.id, name: p.name) } label: { ProgrammeRow(programme: p) }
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
        .navigationTitle("البرامج")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { creating = true } label: { Label("برنامج جديد", systemImage: "plus") }
            }
        }
        .task { await load() }
        .sheet(isPresented: $creating) {
            ProgrammeWizardView { message in
                toast = message
                Task { await load() }
            }
        }
        .toast($toast)
    }

    private func load() async {
        do { rows = try await API.programmes(); error = nil }
        catch { if rows == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }
}

struct ProgrammeRow: View {
    let programme: ProgrammeInfo

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .top) {
                Text(programme.name).font(.wathb(16, .medium))
                Spacer()
                StatusBadge(text: ProgrammeLabels.stage(programme.stage), color: ProgrammeLabels.stageColor(programme.stage))
            }
            Text(programme.institution.name).font(.wathb(14)).foregroundStyle(Brand.muted)
            Text("\(ProgrammeLabels.category(programme.category)) · \(ArabicFormat.date(programme.startDate)) – \(ArabicFormat.date(programme.endDate))")
                .font(.wathb(13)).foregroundStyle(Brand.muted)
        }
        .card()
    }
}

/// «برنامج جديد» in four steps (ProgrammeFormModel); the businesses are added right after the programme is created.
struct ProgrammeWizardView: View {
    let onDone: (String) -> Void
    @State private var model = ProgrammeFormModel()
    @State private var institutions: [InstitutionRow]?
    @State private var loadError: String?
    @State private var suggestionsState: LoadState = .idle
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    enum LoadState: Equatable { case idle, loading, loaded, failed(String) }

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                stepper
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        switch model.step {
                        case .basics: basics
                        case .money: money
                        case .businesses: businesses
                        case .review: review
                        }
                        FieldError(text: error)
                    }
                    .padding(20)
                }
                .scrollDismissesKeyboard(.interactively)
                footer
            }
            .background(Brand.background)
            .navigationTitle("برنامج جديد")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .interactiveDismissDisabled(busy)
        .task { await loadInstitutions() }
    }

    // MARK: Steps

    private var stepper: some View {
        HStack(spacing: 6) {
            ForEach(ProgrammeFormModel.Step.allCases, id: \.self) { s in
                VStack(spacing: 4) {
                    Capsule().fill(s.rawValue <= model.step.rawValue ? Brand.primary : Brand.border).frame(height: 4)
                    Text(s.title).font(.wathb(12, s == model.step ? .bold : .regular))
                        .foregroundStyle(s == model.step ? Brand.primary : Brand.muted)
                }
            }
        }
        .padding(.horizontal, 16).padding(.vertical, 10)
        .background(Brand.card)
    }

    private var errors: [ProgrammeFormModel.Field: String] { model.errors(model.step) }

    @ViewBuilder private var basics: some View {
        FormField(label: "اسم البرنامج", text: $model.name)
        FieldError(text: shown(.name))
        if let institutions {
            MenuField(label: "المؤسسة", selection: Binding(
                get: { model.institution.map { String($0.id) } ?? "" },
                set: { id in model.institution = institutions.first { String($0.id) == id }?.ref }),
                      options: institutions.map { (String($0.id), $0.name) }, placeholder: "اختر المؤسسة")
            if institutions.isEmpty { Note(text: "لا مؤسسات بعد. أنشئ مؤسسة من «المؤسسات» أولًا.", background: Brand.note) }
        } else if let loadError {
            MessageView(message: loadError, isError: true) { Task { await loadInstitutions() } }
        } else {
            WakingLoadingView().frame(minHeight: 120)
        }
        FieldError(text: shown(.institution))
        MenuField(label: "مسار التمويل", selection: $model.fundingPath,
                  options: ProgrammeLabels.fundingPaths.filter { model.allowedFundingPaths.contains($0.0) })
        if model.institution?.kind == "WATHB_FUND" {
            Text("برامج صندوق وَثْب مسارها «صندوق وَثْب» فقط.").font(.wathb(13)).foregroundStyle(Brand.muted)
        } else if Session.shared.wathbPaysEnabled {
            MenuField(label: "من يدفع للمنشآت", selection: $model.payer, options: ProgrammeLabels.payers)
            Text(model.payer == "WATHB"
                 ? "تحوّل المؤسسة ميزانية الدعم كاملة إلى وَثْب قبل البداية، ويدفع وَثْب لكل منشأة يوميًا من رصيد البرنامج. لا يجري البرنامج حتى يغطي الوارد الميزانية."
                 : "تدفع المؤسسة حصتها لكل منشأة كل أسبوع، ووَثْب لا يلمس المال.")
                .font(.wathb(13)).foregroundStyle(Brand.muted)
            FieldError(text: shown(.payer))
        } else {
            Text("في الحالتين تدفع المؤسسة حصتها لكل منشأة كل أسبوع، ووَثْب لا يلمس المال.")
                .font(.wathb(13)).foregroundStyle(Brand.muted)
        }
        FieldError(text: shown(.fundingPath))
        MenuField(label: "فئة فرص العمل", selection: $model.category, options: ProgrammeLabels.categories,
                  placeholder: "اختر الفئة")
        FieldError(text: shown(.category))
    }

    @ViewBuilder private var money: some View {
        DatePicker("تاريخ البداية", selection: $model.startDate, displayedComponents: .date).environment(\.locale, .arabicDigits).font(.wathb(16))
        DatePicker("تاريخ النهاية", selection: $model.endDate, displayedComponents: .date).environment(\.locale, .arabicDigits).font(.wathb(16))
        FieldError(text: shown(.endDate) ?? shown(.startDate))
        ShekelField(label: "الأجر اليومي المرجعي", text: $model.referenceWage)
        FieldError(text: shown(.referenceWage))
        ShekelField(label: "حصة الدعم لكل يوم موثّق", text: $model.supportPerDay)
        FieldError(text: shown(.supportPerDay))
        Stepper(value: $model.operatingDays, in: 1...7) {
            Text("أيام التشغيل في الأسبوع: \(model.operatingDays.arabic)").font(.wathb(16))
        }
        FieldError(text: shown(.operatingDays))
        ShekelField(label: "الميزانية", text: $model.budget)
        FieldError(text: shown(.budget))
    }

    @ViewBuilder private var businesses: some View {
        Text("منشآت موثّقة من فئة «\(ProgrammeLabels.category(model.category))» لها قدرة وليست في برنامج آخر في الفترة نفسها، الأقل أيامًا مدعومة أولًا. اختر ما تريد، ويمكن الإضافة لاحقًا من صفحة البرنامج.")
            .font(.wathb(14)).foregroundStyle(Brand.muted)
        switch suggestionsState {
        case .idle, .loading:
            WakingLoadingView().frame(minHeight: 160)
        case .failed(let message):
            MessageView(message: message, isError: true) { Task { await loadSuggestions() } }
        case .loaded:
            if model.suggestions.isEmpty { Note(text: "لا منشآت مقترحة لهذه الفئة والفترة.", background: Brand.note) }
            ForEach(model.suggestions) { b in
                Button { toggle(b.id) } label: { suggestionRow(b) }.buttonStyle(.plain)
            }
        }
    }

    private func suggestionRow(_ b: SuggestedBusiness) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: model.selected.contains(b.id) ? "checkmark.circle.fill" : "circle")
                .font(.system(size: 22)).foregroundStyle(model.selected.contains(b.id) ? Brand.primary : Brand.muted)
            VStack(alignment: .leading, spacing: 3) {
                Text(b.name).font(.wathb(16, .medium))
                Text("القدرة: \(b.capacity.arabic) في اليوم · أيام مدعومة في آخر ٣٠ يومًا: \(b.supportedDays30.arabic)")
                    .font(.wathb(13)).foregroundStyle(Brand.muted)
                Text("السقف الأسبوعي: \(model.weeklyCap(capacity: b.capacity).arabic) يومًا")
                    .font(.wathb(13, .medium)).foregroundStyle(Brand.primary)
            }
            Spacer()
        }
        .card()
    }

    @ViewBuilder private var review: some View {
        VStack(alignment: .leading, spacing: 8) {
            DetailRow(label: "الاسم", value: model.name.trimmed)
            DetailRow(label: "المؤسسة", value: model.institution?.name ?? "—")
            DetailRow(label: "مسار التمويل", value: ProgrammeLabels.fundingPath(model.fundingPath))
            if model.fundingPath != "FUND" {
                DetailRow(label: "من يدفع للمنشآت", value: ProgrammeLabels.payer(model.payer))
            }
            DetailRow(label: "الفئة", value: ProgrammeLabels.category(model.category))
            DetailRow(label: "المدة", value: "\(ArabicFormat.date(APIDate.string(model.startDate))) – \(ArabicFormat.date(APIDate.string(model.endDate)))")
            DetailRow(label: "الأجر المرجعي", value: amount(model.referenceWageAgorot))
            DetailRow(label: "حصة الدعم لليوم", value: amount(model.supportPerDayAgorot))
            DetailRow(label: "أيام التشغيل", value: "\(model.operatingDays.arabic) في الأسبوع")
            DetailRow(label: "الميزانية", value: amount(model.budgetAgorot))
            DetailRow(label: "الأهلية", value: "مفتوح لكل عامل موثّق")
        }
        .card()
        SectionHeading(title: "المنشآت (\(model.selected.count.arabic))")
        let chosen = model.suggestions.filter { model.selected.contains($0.id) }
        if chosen.isEmpty { Note(text: "لم تختر منشآت. يمكنك إضافتها من صفحة البرنامج.", background: Brand.note) }
        ForEach(chosen) { b in
            DetailRow(label: b.name, value: "سقف \(model.weeklyCap(capacity: b.capacity).arabic) يومًا في الأسبوع")
        }
    }

    private var footer: some View {
        HStack(spacing: 10) {
            if model.step != .basics {
                Button("السابق") { go(-1) }.buttonStyle(OutlineButtonStyle()).disabled(busy)
            }
            if model.step == .review {
                LoadingButton(title: "إنشاء البرنامج", loading: busy) { create() }
                    .disabled(model.request == nil)
            } else {
                Button("التالي") { go(1) }.buttonStyle(PrimaryButtonStyle())
            }
        }
        .padding(16)
        .background(Brand.card)
    }

    // MARK: Actions

    @State private var tried: Set<ProgrammeFormModel.Step> = []

    /// A step's errors show once the admin has tried to leave it (or the server refused).
    private func shown(_ field: ProgrammeFormModel.Field) -> String? {
        guard tried.contains(model.step) || model.serverErrors[field] != nil else { return nil }
        return errors[field]
    }

    private func go(_ delta: Int) {
        error = nil
        if delta > 0 {
            tried.insert(model.step)
            guard model.canContinue(model.step) else { return }
        }
        guard let next = ProgrammeFormModel.Step(rawValue: model.step.rawValue + delta) else { return }
        withAnimation { model.step = next }
        if next == .businesses { Task { await loadSuggestions() } }
    }

    private func toggle(_ id: Int) {
        if model.selected.contains(id) { model.selected.remove(id) } else { model.selected.insert(id) }
    }

    private func amount(_ agorot: Int?) -> String {
        guard let agorot else { return "—" }
        return "\(Shekels.text(agorot).arabicDigits.replacingOccurrences(of: ".", with: "٫")) ₪"
    }

    private func loadInstitutions() async {
        do { institutions = try await API.institutions(); loadError = nil }
        catch { loadError = error.localizedDescription }
    }

    private func loadSuggestions() async {
        suggestionsState = .loading
        do {
            model.suggestions = try await API.suggestedBusinesses(
                category: model.category, start: APIDate.string(model.startDate), end: APIDate.string(model.endDate))
            model.selected = model.selected.intersection(model.suggestions.map(\.id))
            suggestionsState = .loaded
        } catch { suggestionsState = .failed(error.localizedDescription) }
    }

    private func create() {
        guard let request = model.request else { return }
        busy = true
        error = nil
        Task {
            defer { busy = false }
            let programme: ProgrammeInfo
            do { programme = try await API.createProgramme(request) }
            catch let e as APIError {
                if let body = e.body, let json = try? JSONSerialization.jsonObject(with: body) as? [String: Any] {
                    model.apply(serverErrors: json)
                    tried.insert(model.step)
                }
                error = e.message
                return
            } catch { self.error = error.localizedDescription; return }
            let ids = Array(model.selected)
            if !ids.isEmpty {
                do { _ = try await API.addBusinesses(programme: programme.id, ids: ids) }
                catch {
                    onDone("أُنشئ «\(programme.name)»، لكن تعذّرت إضافة المنشآت: \(error.localizedDescription) أضفها من صفحة البرنامج.")
                    dismiss()
                    return
                }
            }
            onDone("أُنشئ «\(programme.name)»\(ids.isEmpty ? "" : " مع \(ids.count.arabic) منشآت")")
            dismiss()
        }
    }
}
