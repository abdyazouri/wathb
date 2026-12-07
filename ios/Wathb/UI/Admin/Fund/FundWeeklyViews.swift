import SwiftUI

// «فحص الأربعاء» and the fund side of a programme: the weekly check reserves each chosen programme's quorum from
// its category pool, activates the programme for the week, and later settles the week and returns the rest.

/// A thin bar for a percentage (coverage = pool balance ÷ quorum).
struct CoverageBar: View {
    let percent: Int

    var body: some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                Capsule().fill(Brand.border)
                Capsule().fill(percent >= 100 ? Brand.primary : Color(hex: 0xC98A00))
                    .frame(width: geo.size.width * CGFloat(min(percent, 100)) / 100)
            }
        }
        .frame(height: 8)
        .environment(\.layoutDirection, .rightToLeft)
    }
}

enum FundWeekLabels {
    /// "2026-11-28" → «السبت ٢٨ نوفمبر ٢٠٢٦»
    static func saturday(_ iso: String) -> String { "السبت \(ArabicFormat.date(iso))" }

    static func saturday(onOrBefore date: Date) -> Date {
        let calendar = Calendar(identifier: .gregorian)
        let weekday = calendar.component(.weekday, from: date)  // Sunday 1 … Saturday 7
        return calendar.date(byAdding: .day, value: -(weekday % 7), to: calendar.startOfDay(for: date)) ?? date
    }
}

// MARK: - «فحص الأربعاء»

struct FundCheckView: View {
    @State private var preview: CheckPreview?
    @State private var history: [CheckRecord]?
    @State private var error: String?
    @State private var running = false
    @State private var demoWeek = FundWeekLabels.saturday(onOrBefore: Date())
    @State private var toast: String?
    private var session: Session { .shared }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if let preview {
                    Note(text: "يجري الفحص كل أربعاء الساعة \(preview.checkTime.arabicDigits) بتوقيت غزة للأسبوع الذي يبدأ \(FundWeekLabels.saturday(preview.targetWeek)).",
                         background: Brand.cream)
                    runSection(preview)
                    SectionHeading(title: "لو جرى الفحص الآن")
                    if preview.categories.isEmpty { Note(text: "لا برامج صندوق تنتظر هذا الأسبوع.", background: Brand.cream) }
                    ForEach(preview.categories) { category($0) }
                    SectionHeading(title: "الفحوص السابقة")
                    if let history {
                        if history.isEmpty { Text("لم يجرِ أي فحص بعد.").font(.wathb(14)).foregroundStyle(Brand.muted) }
                        ForEach(history) { record($0) }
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
        .navigationTitle("فحص الأربعاء")
        .navigationBarTitleDisplayMode(.inline)
        .task { await load() }
        .toast($toast)
    }

    @ViewBuilder private func runSection(_ p: CheckPreview) -> some View {
        if session.demoMode {
            VStack(alignment: .leading, spacing: 8) {
                DatePicker("الأسبوع", selection: $demoWeek, displayedComponents: .date).font(.wathb(15))
                Text("يجري الفحص للأسبوع الذي يبدأ \(FundWeekLabels.saturday(APIDate.string(FundWeekLabels.saturday(onOrBefore: demoWeek)))) (يُسمح بأسبوع مضى في العرض).")
                    .font(.wathb(13)).foregroundStyle(Brand.muted)
                LoadingButton(title: "تشغيل الفحص الآن", loading: running) {
                    run(APIDate.string(FundWeekLabels.saturday(onOrBefore: demoWeek)))
                }
            }
            .card()
        } else {
            LoadingButton(title: "تشغيل الفحص", loading: running) { run(nil) }
                .disabled(!p.canRunNow)
            if !p.canRunNow {
                Text("يُشغَّل بعد موعد الفحص، إن لم يكن قد جرى.").font(.wathb(13)).foregroundStyle(Brand.muted)
            }
        }
    }

    private func category(_ c: CheckPreviewCategory) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(c.categoryDisplay).font(.wathb(16, .bold))
                Spacer()
                Text("الرصيد \(c.balance.display)").font(.wathb(14, .medium)).foregroundStyle(Brand.primary)
            }
            ForEach(c.waiting) { w in
                VStack(alignment: .leading, spacing: 4) {
                    HStack {
                        Text(w.name).font(.wathb(15, .medium))
                        Spacer()
                        if w.wouldActivate == true { StatusBadge(text: "يُفعَّل", color: Brand.primary) }
                    }
                    Text("النصاب \(w.quorum.display) · انتظر \(w.checksWaited.arabic) فحصًا").font(.wathb(13))
                        .foregroundStyle(Brand.muted)
                    if let coverage = w.coveragePercent {
                        CoverageBar(percent: coverage)
                        Text("التغطية \(coverage.arabic)٪").font(.wathb(12)).foregroundStyle(Brand.muted)
                    }
                }
                .padding(.vertical, 4)
            }
            Divider()
            DetailRow(label: "يُحجز", value: c.wouldReserve.display)
            DetailRow(label: "الرصيد بعده", value: c.balanceAfter.display)
            if !c.note.isEmpty { Text(c.note).font(.wathb(12)).foregroundStyle(Brand.muted) }
        }
        .card()
    }

    private func record(_ r: CheckRecord) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text("أسبوع \(FundWeekLabels.saturday(r.targetWeek))").font(.wathb(15, .medium))
                Spacer()
                Text(r.triggerDisplay).font(.wathb(12)).foregroundStyle(Brand.muted)
            }
            if r.categories.isEmpty { Text("لا برامج كانت تنتظر.").font(.wathb(13)).foregroundStyle(Brand.muted) }
            ForEach(r.categories) { c in
                let names = c.waiting.filter { c.chosen.contains($0.programmeId) }.map(\.name)
                Text("\(c.categoryDisplay): حُجز \(c.reserved.display) من \(c.balanceBefore.display)، وبقي \(c.balanceAfter.display)")
                    .font(.wathb(13))
                Text(names.isEmpty ? "لم يُفعَّل برنامج." : "فُعّل: \(names.joined(separator: "، "))")
                    .font(.wathb(13)).foregroundStyle(Brand.muted)
            }
        }
        .card()
    }

    private func load() async {
        do {
            async let p = API.fundCheckPreview()
            async let h = API.fundCheckHistory()
            (preview, history) = try await (p, h)
            error = nil
        } catch {
            if preview == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription }
        }
    }

    private func run(_ week: String?) {
        running = true
        Task {
            defer { running = false }
            do {
                let r = try await API.runFundCheck(weekStart: week)
                let activated = r.categories.reduce(0) { $0 + $1.chosen.count }
                toast = "جرى الفحص لأسبوع \(FundWeekLabels.saturday(r.targetWeek)): فُعّل \(activated.arabic) برنامج"
                await load()
            } catch { toast = error.localizedDescription }
        }
    }
}

// MARK: - The fund side of a programme

struct FundProgrammeSection: View {
    let programmeId: Int
    let reloadToken: Int
    @State private var status: FundProgrammeStatus?
    @State private var error: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            SectionHeading(title: "صندوق وَثْب")
            if let s = status {
                HStack {
                    StatusBadge(text: stateLabel(s), color: s.state == "ACTIVE" ? Brand.primary : Color(hex: 0x8A5A00))
                    Spacer()
                    Text("انتظر \(s.checksWaited.arabic) فحصًا").font(.wathb(13)).foregroundStyle(Brand.muted)
                }
                VStack(alignment: .leading, spacing: 6) {
                    Text("النصاب لأسبوع \(FundWeekLabels.saturday(s.targetWeek))").font(.wathb(14)).foregroundStyle(Brand.muted)
                    Text(s.quorum.display).font(.wathb(22, .bold)).foregroundStyle(Brand.primary)
                    Text("\(s.quorumDetails.supportPerDay.display) × \(s.quorumDetails.workerDays.arabic) يوم عمل")
                        .font(.wathb(14))
                    ForEach(s.quorumDetails.businesses) { b in
                        Text("\(b.name): \(b.capacity.arabic) عمال × \(b.days.arabic) أيام = \(b.workerDays.arabic)")
                            .font(.wathb(13)).foregroundStyle(Brand.muted)
                    }
                    Text("رصيد وعاء الفئة الآن \(s.categoryBalance.display)").font(.wathb(13)).foregroundStyle(Brand.muted)
                }
                .card()
                if s.weeks.isEmpty { Note(text: "لم يُفعَّل البرنامج لأي أسبوع بعد.", background: Brand.cream) }
                ForEach(s.weeks) { w in
                    NavigationLink { FundWeekView(weekId: w.id) } label: { weekRow(w) }.buttonStyle(.plain)
                }
            } else if let error {
                MessageView(message: error, isError: true) { Task { await load() } }
            } else {
                WakingLoadingView().frame(minHeight: 120)
            }
        }
        .task(id: reloadToken) { await load() }
    }

    private func stateLabel(_ s: FundProgrammeStatus) -> String {
        switch s.state {
        case "ACTIVE":
            let week = s.weeks.first { $0.status == "ACTIVE" }?.weekStart ?? s.targetWeek
            return "مفعّل للأسبوع الذي يبدأ \(FundWeekLabels.saturday(week))"
        case "SETTLING": return "تسوية"
        default: return "تجميع"
        }
    }

    private func weekRow(_ w: FundWeek) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text("أسبوع \(FundWeekLabels.saturday(w.weekStart))").font(.wathb(15, .medium))
                Spacer()
                StatusBadge(text: w.statusDisplay, color: w.status == "ACTIVE" ? Brand.primary : Brand.muted)
            }
            Text("محجوز \(w.reserved.display) · مستحق \(w.due.display) · مدفوع \(w.paid.display) · مُعاد \(w.released.display)")
                .font(.wathb(13)).foregroundStyle(Brand.muted)
        }
        .card()
    }

    private func load() async {
        do { status = try await API.fundProgramme(programmeId); error = nil }
        catch { self.error = error.localizedDescription }
    }
}

struct FundWeekView: View {
    let weekId: Int
    @State private var week: FundWeekDetail?
    @State private var error: String?
    @State private var paying: FundLine?
    @State private var settling = false
    @State private var toast: String?
    private var session: Session { .shared }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                if let w = week {
                    VStack(alignment: .leading, spacing: 6) {
                        DetailRow(label: "الحالة", value: w.statusDisplay)
                        DetailRow(label: "المحجوز", value: w.reserved.display)
                        DetailRow(label: "المستحق", value: w.due.display)
                        DetailRow(label: "المدفوع", value: w.paid.display)
                        DetailRow(label: "المُعاد للوعاء", value: w.released.display)
                        if w.status == "ACTIVE" {
                            DetailRow(label: "يُسوّى في", value: ArabicFormat.date(w.settlesOn))
                        }
                    }
                    .card()
                    SectionHeading(title: "الكشف")
                    if w.lines.isEmpty { Note(text: "لا أيام موثّقة في هذا الأسبوع بعد.", background: Brand.cream) }
                    ForEach(w.lines) { line($0) }
                    if session.demoMode && w.status == "ACTIVE" {
                        LoadingButton(title: "إقفال الأسبوع الآن", loading: settling, color: Brand.secondary) { settle() }
                        Text("على الخادم التجريبي فقط: تسوية الأسبوع وإعادة ما لم يُستحق إلى الوعاء.")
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
        .navigationTitle(week.map { "أسبوع \(FundWeekLabels.saturday($0.weekStart))" } ?? "أسبوع")
        .navigationBarTitleDisplayMode(.inline)
        .task { await load() }
        .sheet(item: $paying) { line in
            FundPaymentSheet(line: line) { message in toast = message; Task { await load() } }
        }
        .toast($toast)
    }

    private func line(_ l: FundLine) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(l.business).font(.wathb(15, .medium))
                Spacer()
                Text(l.amountDue.display).font(.wathb(16, .bold)).foregroundStyle(Brand.primary)
            }
            Text("\(l.verifiedDays.arabic) يومًا موثّقًا\(l.adjustmentDays > 0 ? " + تسوية \(l.adjustmentDays.arabic)" : "")")
                .font(.wathb(13)).foregroundStyle(Brand.muted)
            if let p = l.payment {
                Text("دُفعت · الرقم \(p.reference) · \(p.businessStatus == "CONFIRMED" ? "أكّدت المنشأة الاستلام" : p.businessStatus == "NOT_RECEIVED" ? "المنشأة لم تستلم" : "بانتظار تأكيد المنشأة")")
                    .font(.wathb(13)).foregroundStyle(Brand.muted)
            } else if l.canPay {
                Button("تسجيل دفعة") { paying = l }.font(.wathb(14, .medium))
            }
        }
        .card()
    }

    private func load() async {
        do { week = try await API.fundWeek(weekId); error = nil }
        catch { if week == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }

    private func settle() {
        settling = true
        Task {
            defer { settling = false }
            do {
                let w = try await API.settleFundWeekNow(weekId)
                toast = "سُوّي الأسبوع: عاد \(w.released.display) إلى الوعاء"
                await load()
            } catch { toast = error.localizedDescription }
        }
    }
}

/// The Wathb admin, acting as the fund's finance, records the payment of a line (reference required).
struct FundPaymentSheet: View {
    let line: FundLine
    let onDone: (String) -> Void
    @State private var reference = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: 14) {
                Text("\(line.business): \(line.amountDue.display)").font(.wathb(17, .bold))
                Text("يدفع صندوق وَثْب حصة الدعم من حساب الحملات المخصص، ثم يسجّل هنا رقم العملية. تؤكد المنشأة الاستلام من تطبيقها.")
                    .font(.wathb(14)).foregroundStyle(Brand.muted)
                FormField(label: "رقم العملية", text: $reference)
                FieldError(text: error)
                LoadingButton(title: "تسجيل الدفعة", loading: busy) { pay() }.disabled(reference.isBlank)
                Spacer()
            }
            .padding(20)
            .navigationTitle("تسجيل دفعة")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.medium])
    }

    private func pay() {
        busy = true
        Task {
            defer { busy = false }
            do {
                _ = try await API.recordFundPayment(line: line.id, reference: reference.trimmed)
                onDone("سُجّلت الدفعة، وأُبلغت المنشأة لتؤكد الاستلام")
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}
