import SwiftUI

/// A programme: details (with «تعديل»), participating businesses (add from the suggestions, «إنهاء المشاركة»), the
/// summary numbers (the /org/ dashboard's) and, on the demo service, «محاكاة أسبوع (عرض)».
struct ProgrammeDetailView: View {
    let id: Int
    let name: String
    @State private var programme: ProgrammeInfo?
    @State private var summary: ProgrammeSummary?
    @State private var error: String?
    @State private var editing = false
    @State private var adding = false
    @State private var ending: ProgrammeMembership?
    @State private var consenting: ConsentTarget?
    @State private var simulating = false
    @State private var cancelling = false
    @State private var toast: String?
    @State private var reloadToken = 0
    private var session: Session { .shared }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if let programme {
                    header(programme)
                    details(programme)
                    if programme.showsCancel {
                        Button("إلغاء البرنامج قبل بدايته", role: .destructive) { cancelling = true }
                            .font(.wathb(15, .medium))
                    }
                    if programme.fundingPath == "FUND" {
                        FundProgrammeSection(programmeId: programme.id, reloadToken: reloadToken)
                    }
                    if programme.wathbPays {
                        WathbMoneySection(programme: programme, reloadToken: reloadToken)
                        if session.demoMode {
                            DemoReserveClockSection(programmeId: programme.id) { reloadToken += 1 }
                        }
                    }
                    businessesSection(programme)
                    summarySection
                    if session.demoMode {
                        LoadingButton(title: "محاكاة أسبوع (عرض)", loading: simulating, color: Brand.secondary) { simulate() }
                        Text("على الخادم التجريبي فقط: أسبوع من الأيام المُقرّة للمنشآت التجريبية، ضمن سقف كل منشأة.")
                            .font(.wathb(12)).foregroundStyle(Brand.muted)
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
        .navigationTitle(programme?.name ?? name)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if let programme, !programme.isCancelled {
                ToolbarItem(placement: .primaryAction) { Button("تعديل") { editing = true } }
            }
        }
        .task { await load() }
        .sheet(isPresented: $editing) {
            if let programme {
                ProgrammeEditSheet(programme: programme) { updated in
                    self.programme = updated
                    toast = "حُفظ التعديل"
                    Task { await load() }
                }
            }
        }
        .sheet(isPresented: $adding) {
            AddBusinessesSheet(programmeId: id, operatingDays: programme?.operatingDaysPerWeek ?? 6) { count in
                toast = "أُضيفت \(count.arabic) منشآت"
                Task { await load() }
            }
        }
        .sheet(isPresented: $cancelling) {
            NotesSheet(title: "إلغاء البرنامج قبل بدايته", message: cancelMessage) { _, note in
                programme = try await API.cancelProgrammeBeforeStart(id, note: note)
                toast = "أُلغي البرنامج"
                await load()
            }
        }
        .sheet(item: $consenting) { target in
            NotesSheet(title: target.withdraw ? "سحب موافقة المحفظة" : "موافقة على مشاركة المحفظة",
                       message: target.withdraw
                           ? "لن تظهر محفظة «\(target.membership.name)» في ملف الدفع للمؤسسة بعد الآن."
                           : "تظهر محفظة استلام الدعم لـ«\(target.membership.name)» في ملف الدفع لقسم المالية في المؤسسة. اكتب كيف وافقت المنشأة، مثل «وافق بالتلفون يوم كذا».",
                       subtitle: target.membership.name) { _, note in
                if target.withdraw {
                    _ = try await API.withdrawPayoutConsent(programme: id, membership: target.membership.id, note: note)
                    toast = "سُحبت الموافقة"
                } else {
                    _ = try await API.recordPayoutConsent(programme: id, membership: target.membership.id, note: note)
                    toast = "سُجّلت الموافقة"
                }
                await load()
            }
        }
        .alert("إنهاء المشاركة", isPresented: Binding(get: { ending != nil }, set: { if !$0 { ending = nil } }),
               presenting: ending) { m in
            Button("إنهاء المشاركة اليوم", role: .destructive) { end(m) }
            Button("تراجع", role: .cancel) {}
        } message: { m in
            Text("تنتهي مشاركة «\(m.name)» اليوم. فرص العمل بعد اليوم التي لم يُقبل فيها عامل تخرج من البرنامج.")
        }
        .toast($toast)
    }

    /// The WATHB wording for a «وَثْب يدفع عنكم» programme (its money goes back); the same rule without money otherwise.
    private var cancelMessage: String {
        if programme?.wathbPays == true {
            return AppRules.text("wathb_cancel_admin", "لا تُدعم أي فرصة عمل فيه، ويُعاد كل ما وصل خلال ١٤ يومًا من اليوم.")
        }
        return AppRules.text("programme_cancel_admin",
                             "لا تُدعم أي فرصة عمل فيه، وتنتهي مشاركة منشآته اليوم، ولا يدخل فحص الصندوق ولا خيارات المتبرعين.")
    }

    // MARK: Sections

    private func header(_ p: ProgrammeInfo) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(p.institution.name).font(.wathb(15)).foregroundStyle(Brand.muted)
                Spacer()
                StatusBadge(text: ProgrammeLabels.stage(p.stage), color: ProgrammeLabels.stageColor(p.stage))
            }
            Text(ProgrammeLabels.span(category: p.category, start: p.startDate, end: p.endDate))
                .font(.wathb(14)).foregroundStyle(Brand.muted)
        }
    }

    private func details(_ p: ProgrammeInfo) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            DetailRow(label: "مسار التمويل", value: ProgrammeLabels.fundingPath(p.fundingPath))
            if p.fundingPath != "FUND", let payer = p.payerDisplay { DetailRow(label: "من يدفع للمنشآت", value: payer) }
            if let cancelled = p.cancelledOn { DetailRow(label: "أُلغي", value: ArabicFormat.date(cancelled)) }
            DetailRow(label: "الأجر المرجعي", value: p.referenceDailyWage.amount.shekels)
            DetailRow(label: "حصة الدعم لليوم", value: p.supportPerDay.amount.shekels)
            DetailRow(label: "أيام التشغيل", value: "\(p.operatingDaysPerWeek.arabic) في الأسبوع")
            DetailRow(label: "الميزانية", value: p.supportBudget.amount.shekels)
            DetailRow(label: "الأهلية", value: p.eligibilityDisplay)
            DetailRow(label: "طريقة دفع الحصة", value: p.sharePaymentMethod)
        }
        .card()
    }

    @ViewBuilder private func businessesSection(_ p: ProgrammeInfo) -> some View {
        SectionHeading(title: "المنشآت", trailing: p.isCancelled ? nil : AnyView(
            Button { adding = true } label: { Label("إضافة", systemImage: "plus") }.font(.wathb(15, .medium))))
        let list = p.businesses ?? []
        if list.isEmpty { Note(text: "لا منشآت في البرنامج بعد.", background: Brand.note) }
        ForEach(list) { m in
            VStack(alignment: .leading, spacing: 4) {
                Text(m.name).font(.wathb(16, .medium))
                Text(capLine(m)).font(.wathb(13)).foregroundStyle(Brand.muted)
                if let left = m.leftOn {
                    Text("انتهت مشاركتها في \(ArabicFormat.date(left))").font(.wathb(13)).foregroundStyle(Brand.muted)
                } else if p.stage != "ENDED" && !p.isCancelled {
                    Button("إنهاء المشاركة", role: .destructive) { ending = m }.font(.wathb(14, .medium))
                }
                if p.fundingPath != "FUND" { consentLine(m) }
            }
            .card()
        }
    }

    /// Whether the institution's FINANCE file shows this business's support wallet (its consent, recorded here).
    @ViewBuilder private func consentLine(_ m: ProgrammeMembership) -> some View {
        if let consent = m.payoutWalletConsent {
            Text("وافقت على مشاركة محفظة الدعم مع المؤسسة (\(ArabicFormat.date(consent.at))): \(consent.note)")
                .font(.wathb(13)).foregroundStyle(Brand.muted)
            Button("سحب الموافقة") { consenting = ConsentTarget(membership: m, withdraw: true) }.font(.wathb(14))
        } else {
            Button("تسجيل موافقتها على مشاركة المحفظة") { consenting = ConsentTarget(membership: m, withdraw: false) }
                .font(.wathb(14))
        }
    }

    struct ConsentTarget: Identifiable {
        let membership: ProgrammeMembership
        let withdraw: Bool
        var id: String { "\(membership.id)-\(withdraw)" }
    }

    private func capLine(_ m: ProgrammeMembership) -> String {
        var parts = ["منذ \(ArabicFormat.date(m.joinedOn))"]
        if let cap = m.weeklyCap { parts.append("السقف الأسبوعي \(cap.arabic) يومًا") }
        if let capacity = m.capacity { parts.append("القدرة \(capacity.arabic) في اليوم") }
        return parts.joined(separator: " · ")
    }

    @ViewBuilder private var summarySection: some View {
        SectionHeading(title: "الملخّص")
        if let s = summary {
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 10) {
                if let p = s.placements {
                    // a placement programme: the portal dashboard's definitions, each day counted once
                    stat("الأيام الموثّقة", p.verified.arabic, "بإثبات آخر \(p.otherProof.arabic)")
                    stat("الأيام المسجَّلة", p.recorded.arabic,
                         "لم يُدفع أجرها بعد \(p.unpaid.arabic) · بانتظار الإقرار \(p.awaiting.arabic) · اعتراض مفتوح \(p.disputed.arabic)")
                    stat("أيام خارج المسجَّلة", p.outside.arabic, "غياب \(p.absent.arabic) · بعذر \(p.excused.arabic) · لم تُسجَّل بعد \(p.open.arabic)")
                } else {
                    stat("الأيام الموثّقة", s.days.verified.arabic)
                    stat("بإثبات آخر", s.days.otherProof.arabic)
                    stat("قيد الانتظار", s.days.pending.arabic,
                         "بانتظار الإقرار \(s.days.awaitingAck.arabic) · اعتراض مفتوح \(s.days.openDispute.arabic)")
                }
                stat("الأجور المدفوعة", s.wagesPaid.amount.shekels)
                stat("العمال", s.workers.worked.arabic,
                     s.workers.worked > 0 ? "من \(s.workers.minDays.arabic) إلى \(s.workers.maxDays.arabic) أيام" : nil)
                stat("المنشآت النشطة", s.businesses.active.arabic, "من \(s.businesses.participating.arabic) مشاركة")
                stat("حصة الدعم المستحقة", s.supportDue.amount.shekels, "المدفوع منها \(s.supportPaid.amount.shekels)")
                stat("الميزانية المستخدمة", "\(s.budget.percent.arabic)٪", "من \(s.budget.amount.shekels)")
            }
            if !s.weeks.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    Text("الأيام الموثّقة في كل أسبوع").font(.wathb(14, .medium))
                    ForEach(s.weeks) { w in
                        DetailRow(label: "الأسبوع \(w.number.arabic) · \(ArabicFormat.date(w.start))", value: w.verifiedDays.arabic)
                    }
                }
                .card()
            }
        } else {
            WakingLoadingView().frame(minHeight: 120)
        }
    }

    private func stat(_ label: String, _ value: String, _ sub: String? = nil) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label).font(.wathb(13)).foregroundStyle(Brand.muted)
            Text(value).font(.wathb(20, .bold)).foregroundStyle(Brand.primary)
            if let sub { Text(sub).font(.wathb(12)).foregroundStyle(Brand.muted) }
        }
        .frame(maxWidth: .infinity, minHeight: 84, alignment: .topLeading)
        .card()
    }

    // MARK: Actions

    private func load() async {
        do {
            async let p = API.programme(id)
            async let s = API.programmeSummary(id)
            (programme, summary) = try await (p, s)
            error = nil
            reloadToken += 1
        } catch {
            if programme == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription }
        }
    }

    private func end(_ m: ProgrammeMembership) {
        Task {
            do { _ = try await API.endParticipation(programme: id, membership: m.id); toast = "انتهت مشاركة «\(m.name)»" }
            catch { toast = error.localizedDescription }
            await load()
        }
    }

    private func simulate() {
        simulating = true
        Task {
            defer { simulating = false }
            do {
                let r = try await API.simulateWeek(programme: id)
                toast = "أُضيف الأسبوع \(r.weekNumber.arabic): \(r.daysCreated.arabic) يومًا مُقرًّا"
                await load()
            } catch { toast = error.localizedDescription }
        }
    }
}

/// Editing: before the start date every field; after it only a later end date and a higher budget (the others are
/// disabled). The server's refusal, with its locked fields, is shown as it comes.
struct ProgrammeEditSheet: View {
    let programme: ProgrammeInfo
    let onSaved: (ProgrammeInfo) -> Void
    @State private var name: String
    @State private var category: String
    @State private var startDate: Date
    @State private var endDate: Date
    @State private var referenceWage: String
    @State private var supportPerDay: String
    @State private var operatingDays: Int
    @State private var budget: String
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    init(programme: ProgrammeInfo, onSaved: @escaping (ProgrammeInfo) -> Void) {
        self.programme = programme
        self.onSaved = onSaved
        _name = State(initialValue: programme.name)
        _category = State(initialValue: programme.category)
        _startDate = State(initialValue: APIDate.date(programme.startDate) ?? Date())
        _endDate = State(initialValue: APIDate.date(programme.endDate) ?? Date())
        _referenceWage = State(initialValue: Shekels.text(programme.referenceDailyWage.amount))
        _supportPerDay = State(initialValue: Shekels.text(programme.supportPerDay.amount))
        _operatingDays = State(initialValue: programme.operatingDaysPerWeek)
        _budget = State(initialValue: Shekels.text(programme.supportBudget.amount))
    }

    private var started: Bool { programme.stage != "BEFORE_START" }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    if started {
                        Note(text: "بدأ البرنامج: يمكن فقط تأخير تاريخ النهاية أو زيادة الميزانية.", background: Brand.note)
                    }
                    FormField(label: "اسم البرنامج", text: $name).disabled(started).opacity(started ? 0.5 : 1)
                    MenuField(label: "فئة فرص العمل", selection: $category, options: ProgrammeLabels.categories,
                              disabled: started)
                    DatePicker("تاريخ البداية", selection: $startDate, displayedComponents: .date).environment(\.locale, .arabicDigits)
                        .disabled(started).opacity(started ? 0.5 : 1)
                    DatePicker("تاريخ النهاية", selection: $endDate, displayedComponents: .date).environment(\.locale, .arabicDigits)
                    ShekelField(label: "الأجر اليومي المرجعي", text: $referenceWage, disabled: started)
                    ShekelField(label: "حصة الدعم لكل يوم موثّق", text: $supportPerDay, disabled: started)
                    Stepper(value: $operatingDays, in: 1...7) {
                        Text("أيام التشغيل في الأسبوع: \(operatingDays.arabic)")
                    }
                    .disabled(started).opacity(started ? 0.5 : 1)
                    ShekelField(label: "الميزانية", text: $budget)
                    FieldError(text: error)
                    LoadingButton(title: "حفظ", loading: busy) { save() }
                }
                .font(.wathb(16))
                .padding(20)
            }
            .navigationTitle("تعديل البرنامج")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
    }

    /// Only what changed; nil when an amount is not a number.
    private var patch: ProgrammePatchRequest? {
        var r = ProgrammePatchRequest()
        guard let wage = Shekels.agorot(referenceWage), let support = Shekels.agorot(supportPerDay),
              let budgetAgorot = Shekels.agorot(budget) else { return nil }
        if name.trimmed != programme.name { r.name = name.trimmed }
        if category != programme.category { r.category = category }
        let start = APIDate.string(startDate), end = APIDate.string(endDate)
        if start != programme.startDate { r.startDate = start }
        if end != programme.endDate { r.endDate = end }
        if wage != programme.referenceDailyWage.amount { r.referenceDailyWage = wage }
        if support != programme.supportPerDay.amount { r.supportPerDay = support }
        if operatingDays != programme.operatingDaysPerWeek { r.operatingDaysPerWeek = operatingDays }
        if budgetAgorot != programme.supportBudget.amount { r.supportBudget = budgetAgorot }
        return r
    }

    private func save() {
        guard let patch else { error = "اكتب المبالغ بالشيكل، بأرقام فقط."; return }
        guard !patch.isEmpty else { dismiss(); return }
        busy = true
        error = nil
        Task {
            defer { busy = false }
            do {
                let updated = try await API.updateProgramme(programme.id, patch)
                onSaved(updated)
                dismiss()
            } catch let e as APIError {
                let locked = (e.field("locked_fields") as? [String])?.map(Self.fieldLabel) ?? []
                error = locked.isEmpty ? e.message : "\(e.message)\nالحقول المقفلة: \(locked.joined(separator: "، "))"
            } catch { self.error = error.localizedDescription }
        }
    }

    static func fieldLabel(_ key: String) -> String {
        switch key {
        case "name": return "الاسم"
        case "category": return "الفئة"
        case "start_date": return "تاريخ البداية"
        case "end_date": return "تاريخ النهاية"
        case "reference_daily_wage": return "الأجر المرجعي"
        case "support_per_day": return "حصة الدعم لليوم"
        case "operating_days_per_week": return "أيام التشغيل"
        case "support_budget": return "الميزانية"
        default: return key
        }
    }
}

/// Add businesses from the programme's suggestions (multi-select), each with the weekly cap it will get.
struct AddBusinessesSheet: View {
    let programmeId: Int
    let operatingDays: Int
    let onAdded: (Int) -> Void
    @State private var suggestions: [SuggestedBusiness]?
    @State private var selected: Set<Int> = []
    @State private var error: String?
    @State private var busy = false
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 10) {
                    if let suggestions {
                        if suggestions.isEmpty { MessageView(message: "لا منشآت مقترحة لهذا البرنامج.") }
                        ForEach(suggestions) { b in
                            Button { toggle(b.id) } label: { row(b) }.buttonStyle(.plain)
                        }
                        FieldError(text: error)
                        LoadingButton(title: "إضافة \(selected.count.arabic) منشآت", loading: busy) { add() }
                            .disabled(selected.isEmpty)
                    } else if let error {
                        MessageView(message: error, isError: true) { Task { await load() } }
                    } else {
                        WakingLoadingView()
                    }
                }
                .padding(16)
            }
            .background(Brand.background)
            .navigationTitle("إضافة منشآت")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .task { await load() }
    }

    private func row(_ b: SuggestedBusiness) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: selected.contains(b.id) ? "checkmark.circle.fill" : "circle")
                .font(.system(size: 22)).foregroundStyle(selected.contains(b.id) ? Brand.primary : Brand.muted)
            VStack(alignment: .leading, spacing: 3) {
                Text(b.name).font(.wathb(16, .medium))
                Text("القدرة: \(b.capacity.arabic) في اليوم · أيام مدعومة في آخر ٣٠ يومًا: \(b.supportedDays30.arabic)")
                    .font(.wathb(13)).foregroundStyle(Brand.muted)
                Text("السقف الأسبوعي: \((b.capacity * operatingDays).arabic) يومًا").font(.wathb(13, .medium))
                    .foregroundStyle(Brand.primary)
            }
            Spacer()
        }
        .card()
    }

    private func toggle(_ id: Int) {
        if selected.contains(id) { selected.remove(id) } else { selected.insert(id) }
    }

    private func load() async {
        do { suggestions = try await API.suggestedBusinesses(programme: programmeId); error = nil }
        catch { self.error = error.localizedDescription }
    }

    private func add() {
        busy = true
        error = nil
        Task {
            defer { busy = false }
            do {
                let added = try await API.addBusinesses(programme: programmeId, ids: Array(selected))
                onAdded(added.count)
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}
