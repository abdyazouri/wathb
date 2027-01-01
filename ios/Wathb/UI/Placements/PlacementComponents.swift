import SwiftUI

/// The shared pieces of «فرص العمل الممتدة»: cards, badges and the small sheets, same words as android.

let placementKind = "فرصة عمل ممتدة"

struct PlacementBadge: View {
    var body: some View { StatusBadge(text: placementKind, color: Brand.secondary) }
}

struct Muted: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View { Text(text).font(.wathb(13)).foregroundStyle(Brand.muted) }
}

struct NoteBox: View {
    let text: String
    var error = false
    var body: some View {
        Note(text: text, background: error ? Brand.errorContainer : Brand.successContainer, foreground: error ? Brand.error : .primary)
    }
}

/// The worker's card: dates, hours, daily wage and the monthly estimate, labelled as the server labels it.
struct PlacementCard: View {
    let placement: Placement
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(placement.title).font(.wathb(17, .medium)).lineLimit(2)
                    Muted(placement.businessName ?? "")
                }
                Spacer()
                PlacementBadge()
            }
            PlacementTerms(placement: placement)
            if let seat = placement.mySeat {
                StatusBadge(text: "مقعدك: \(seat.statusDisplay ?? seat.status)", color: Brand.primary)
            } else if let app = placement.myApplication {
                StatusBadge(text: "طلبك: \(app.statusDisplay ?? app.status)", color: Brand.secondary)
            }
        }
        .card()
    }
}

struct PlacementTerms: View {
    let placement: Placement
    var body: some View {
        let p = placement
        VStack(alignment: .leading, spacing: 4) {
            Text("من \(ArabicFormat.date(p.startDate)) إلى \(ArabicFormat.date(p.endDate))").font(.wathb(15))
            Muted("أيام العمل: \(PlacementLogic.weekdayNames(p.weekdays))")
            Muted("الساعات: \(ArabicFormat.time(p.startTime)) إلى \(ArabicFormat.time(p.endTime))")
            Text("الأجر اليومي: \(p.dailyWage.shekels)").font(.wathb(17, .medium)).foregroundStyle(Brand.primary)
            // a whole number of shekels on one short line: the estimate is for information only
            if let m = p.monthlyEstimate { Muted("تقدير شهري للاطلاع: \(m.amount.wholeShekels)").lineLimit(1) }
            if let city = p.locationCity, !city.isEmpty {
                Muted("الموقع: \(city)" + ((p.locationAddress ?? "").isEmpty ? "" : "، \(p.locationAddress!)"))
            }
            Muted("المقاعد: \((p.seatsHeld ?? 0).arabic) / \((p.seatCount ?? 1).arabic) · \(p.statusDisplay ?? p.status)")
        }
    }
}

func dayStateColor(_ state: String) -> Color {
    switch state {
    case "VERIFIED": return Brand.tertiary
    case "RECORDED": return Brand.primary
    case "ATTENDED", "DONE": return Brand.secondary
    case "ABSENT": return Brand.error
    case "EXCUSED": return Brand.amber
    default: return Brand.muted
    }
}

func periodColor(_ status: String) -> Color {
    switch status {
    case "VERIFIED": return Brand.tertiary
    case "LATE", "DISPUTED": return Brand.error
    case "AWAITING_ACK", "DECLARED": return Brand.primary
    case "DUE": return Brand.amber
    default: return Brand.muted
    }
}

/// One day of the seat's calendar, with its state («حضر», «غائب», «مسجَّل», «موثّق»).
struct SeatDayRow: View {
    let day: SeatDay
    var onOpen: (() -> Void)? = nil
    var onExcuse: (() -> Void)? = nil

    var body: some View {
        HStack(alignment: .center) {
            VStack(alignment: .leading, spacing: 2) {
                Text(ArabicFormat.date(day.workDate)).font(.wathb(15))
                if let a = day.absence, a.isExcused {
                    Muted("العذر: \(a.excuseKindDisplay ?? "")" + ((a.excuseNote ?? "").isEmpty ? "" : " (\(a.excuseNote!))"))
                }
            }
            Spacer()
            StatusBadge(text: (day.stateDisplay ?? "").isEmpty ? day.state : day.stateDisplay!, color: dayStateColor(day.state))
            if day.state == "ABSENT", let onExcuse {
                Button("أضف عذرًا", action: onExcuse).font(.wathb(13, .medium))
            } else if let onOpen, ["UPCOMING", "ATTENDED", "DONE"].contains(day.state) {
                Button("افتح اليوم", action: onOpen).font(.wathb(13, .medium))
            }
        }
        .padding(.vertical, 4)
    }
}

/// The period's amount with its state, told in the viewer's words (the host never reads the worker's «أكّد الاستلام»);
/// the actions come from the caller (one confirmation, one report, or the transfer).
struct PeriodPayCard<Actions: View>: View {
    let pay: PeriodPay
    var viewer: PeriodViewer = .worker
    @ViewBuilder var actions: () -> Actions

    init(pay: PeriodPay, viewer: PeriodViewer = .worker, @ViewBuilder actions: @escaping () -> Actions = { EmptyView() }) {
        self.pay = pay; self.viewer = viewer; self.actions = actions
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top) {
                Text("أجر الفترة \(pay.period)").font(.wathb(15, .medium))
                Spacer()
                StatusBadge(text: (pay.statusDisplay ?? "").isEmpty ? pay.status : pay.statusDisplay!, color: periodColor(pay.status))
            }
            Text(pay.totalAmount.shekels).font(.wathb(22, .bold)).foregroundStyle(Brand.primary)
            Muted("\((pay.daysCount ?? 0).arabic) يوم عمل مسجَّل · موعد الدفع \(ArabicFormat.date(pay.effectiveDueDate))")
            if let m = PlacementLogic.periodMessage(pay, viewer: viewer) { NoteBox(text: m, error: pay.isLate) }
            if let e = PlacementLogic.extensionMessage(pay) { Muted(e) }
            actions()
        }
        .card()
    }
}

// MARK: - sheets

/// A short free-text reason: withdrawal, termination request, cancellation.
struct ReasonSheet: View {
    let title: String
    let message: String
    let confirmLabel: String
    var required = true
    let onConfirm: (String) async throws -> Void
    @State private var reason = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: 12) {
                Text(message).font(.wathb(14)).foregroundStyle(Brand.muted)
                FormField(label: required ? "السبب (مطلوب)" : "السبب (اختياري)", text: $reason)
                if let error { Text(error).font(.wathb(14)).foregroundStyle(Brand.error) }
                LoadingButton(title: confirmLabel, loading: busy, color: Brand.error) {
                    busy = true
                    Task {
                        defer { busy = false }
                        do { try await onConfirm(reason.trimmed); dismiss() } catch { self.error = error.localizedDescription }
                    }
                }
                .disabled(required && reason.isBlank)
                Spacer()
            }
            .padding(20)
            .navigationTitle(title).navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .demoSheetInset()
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.medium])
    }
}

/// The worker's one excuse for an absent day: a kind from the server's list and a short note.
struct ExcuseSheet: View {
    let onConfirm: (_ kind: String, _ note: String) async throws -> Void
    @State private var kind = ""
    @State private var note = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss
    private let kinds = PlacementsGate.rules().options("excuse_kind")

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: 12) {
                Text("تراه المنشأة والمؤسسة. اليوم بعذر لا يُحسب في حد الإنهاء.").font(.wathb(14)).foregroundStyle(Brand.muted)
                Picker("العذر", selection: $kind) { ForEach(kinds, id: \.0) { Text($0.1).tag($0.0) } }.pickerStyle(.inline).labelsHidden()
                FormField(label: "ملاحظة قصيرة (اختياري)", text: $note)
                if let error { Text(error).font(.wathb(14)).foregroundStyle(Brand.error) }
                LoadingButton(title: "إضافة العذر", loading: busy) {
                    busy = true
                    Task {
                        defer { busy = false }
                        do { try await onConfirm(kind, note.trimmed); dismiss() } catch { self.error = error.localizedDescription }
                    }
                }
                .disabled(kind.isEmpty)
                Spacer()
            }
            .padding(20)
            .navigationTitle("عذر عن يوم الغياب").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
            .onAppear { if kind.isEmpty { kind = kinds.first?.0 ?? "" } }
        }
        .demoSheetInset()
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.medium, .large])
    }
}

/// «أبلغ عن مشكلة في الأجر»: short or not arrived, for the whole period (never a part of it).
struct ReportPeriodSheet: View {
    let pay: PeriodPay
    let onConfirm: (_ category: String, _ description: String) async throws -> Void
    @State private var category = "PAYMENT_NOT_RECEIVED"
    @State private var description = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: 12) {
                Text("أجر الفترة \(pay.period): \(pay.totalAmount.shekels). يُحسم البلاغ عن أيام الفترة كلها لدى مشرف وَثْب.")
                    .font(.wathb(14)).foregroundStyle(Brand.muted)
                Picker("", selection: $category) {
                    Text("لم يصل الأجر").tag("PAYMENT_NOT_RECEIVED")
                    Text("وصل ناقصًا").tag("WAGE_DISPUTED")
                }
                .pickerStyle(.segmented)
                FormField(label: "وصف المشكلة (اختياري)", text: $description)
                if let error { Text(error).font(.wathb(14)).foregroundStyle(Brand.error) }
                LoadingButton(title: "إرسال البلاغ", loading: busy, color: Brand.error) {
                    busy = true
                    Task {
                        defer { busy = false }
                        do { try await onConfirm(category, description.trimmed); dismiss() } catch { self.error = error.localizedDescription }
                    }
                }
                Spacer()
            }
            .padding(20)
            .navigationTitle("أبلغ عن مشكلة في الأجر").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .demoSheetInset()
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.medium, .large])
    }
}

/// The host asks to pay later: a reason from the fixed list and a date within the server's maximum.
struct ExtensionRequestSheet: View {
    let pay: PeriodPay
    let onConfirm: (_ reasonKind: String, _ until: String, _ note: String) async throws -> Void
    @State private var reason = ""
    @State private var until = Date()
    @State private var note = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss
    private let rules = PlacementsGate.rules()

    var body: some View {
        let reasons = rules.options("extension_reason")
        let maxDays = rules.maxExtensionDays
        NavigationStack {
            VStack(alignment: .leading, spacing: 12) {
                Text("موعد الدفع الحالي \(ArabicFormat.date(pay.effectiveDueDate)). أقصى تمديد \(String(maxDays).arabicDigits) يومًا. السبب التقني يقرر فيه مشرف وَثْب، وما سواه مدير البرنامج في المؤسسة. يُبلَّغ العامل بالطلب وبالقرار.")
                    .font(.wathb(13)).foregroundStyle(Brand.muted)
                Picker("السبب", selection: $reason) { ForEach(reasons, id: \.0) { Text($0.1).tag($0.0) } }.pickerStyle(.inline).labelsHidden()
                DatePicker("حتى تاريخ", selection: $until, displayedComponents: .date).font(.wathb(15)).environment(\.locale, .arabicDigits)
                FormField(label: "ملاحظة (اختياري)", text: $note)
                if let error { Text(error).font(.wathb(14)).foregroundStyle(Brand.error) }
                LoadingButton(title: "إرسال الطلب", loading: busy) {
                    let iso = Self.iso(until)
                    if let problem = PlacementLogic.extensionDateError(until: iso, effectiveDue: pay.effectiveDueDate, maxDays: maxDays) {
                        error = problem; return
                    }
                    busy = true
                    Task {
                        defer { busy = false }
                        do { try await onConfirm(reason, iso, note.trimmed); dismiss() } catch { self.error = error.localizedDescription }
                    }
                }
                .disabled(reason.isEmpty)
                Spacer()
            }
            .padding(20)
            .navigationTitle("طلب تمديد موعد الدفع").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
            .onAppear {
                if reason.isEmpty { reason = reasons.first?.0 ?? "" }
                if let due = PlacementLogic.isoDay(pay.effectiveDueDate) { until = Calendar(identifier: .gregorian).date(byAdding: .day, value: 1, to: due) ?? due }
            }
        }
        .demoSheetInset()
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.large])
    }

    static func iso(_ date: Date) -> String {
        let f = DateFormatter(); f.calendar = Calendar(identifier: .gregorian); f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC"); f.dateFormat = "yyyy-MM-dd"
        return f.string(from: date)
    }
}

/// The admin settles a disputed period as one day is settled today: «الدفع تم» or «الدفع لم يتم», with a note.
struct PeriodSettleSheet: View {
    let pay: PeriodPay
    /// verify / reject
    let action: String
    let onConfirm: (_ notes: String) async throws -> Void

    var body: some View {
        let verify = action == "verify"
        NotesSheet(
            title: verify ? "تأكيد: الدفع تم (عن الفترة كلها)" : "تأكيد: الدفع لم يتم (عن الفترة كلها)",
            message: verify ? "تُسجَّل أيام الفترة كلها مدفوعة وتُغلق نزاعاتها." : "تعود أيام الفترة مستحقة، وعلى الجهة المستضيفة أن تدفع وتسجّل الدفع من جديد.",
            subtitle: "أجر الفترة \(pay.period): \(pay.totalAmount.shekels) عن \((pay.daysCount ?? 0).arabic) يومًا."
        ) { _, notes in try await onConfirm(notes) }
    }
}

/// A screen that loads an assignment by id, then shows its details (from a seat's calendar).
struct AssignmentLoaderView<Content: View>: View {
    let id: String
    @ViewBuilder let content: (Assignment) -> Content
    @State private var assignment: Assignment?
    @State private var error: String?

    var body: some View {
        Group {
            if let assignment { content(assignment) }
            else if let error { MessageView(message: error, isError: true) { Task { await load() } } }
            else { LoadingView() }
        }
        .task { if assignment == nil { await load() } }
    }

    private func load() async {
        do { assignment = try await API.assignment(id); error = nil } catch { self.error = error.localizedDescription }
    }
}
