import SwiftUI

/// «فرص العمل الممتدة» as the worker sees them (docs/PLACEMENTS.md, section 14). Every section here renders nothing
/// unless the server's rules carry `placements` and the worker has something to show.

@MainActor
@Observable
final class WorkerPlacementsModel {
    var placements: [Placement] = []
    var seats: [Seat] = []
    var loading = true
    var error: String?
    var busy = false
    var toast: String?
    let client: any PlacementsClient

    init(client: any PlacementsClient = LivePlacementsClient()) { self.client = client }

    func load() async {
        guard PlacementsGate.enabled() else { loading = false; return }
        do {
            async let p = client.placements()
            async let s = client.seats()
            (placements, seats) = try await (p, s)
            error = nil
            PlacementsState.shared.set(!placements.isEmpty || !seats.isEmpty)
        } catch {
            self.error = error.localizedDescription
        }
        loading = false
    }

    /// One action at a time, then the lists again.
    func perform(_ success: String, _ action: @escaping () async throws -> Void) {
        guard !busy else { return }
        busy = true
        Task {
            defer { busy = false }
            do { try await action(); toast = success } catch { toast = error.localizedDescription }
            await load()
        }
    }

    func apply(_ placement: Placement, coverNote: String) {
        perform("أُرسل طلبك لفرصة العمل الممتدة") { _ = try await self.client.apply(placement.id, coverNote: coverNote) }
    }
    func withdrawApplication(_ placement: Placement) {
        guard let app = placement.myApplication else { return }
        perform("سُحب طلبك") { _ = try await self.client.withdrawApplication(placement: placement.id, application: app.id) }
    }
    func acceptSeat(_ id: Int) { perform("قبلت المقعد. تظهر أيام عملك يومًا بيوم في «مهامي».") { _ = try await self.client.acceptSeat(id) } }
    func declineSeat(_ id: Int) { perform("رفضت العرض") { _ = try await self.client.declineSeat(id) } }

    /// The placements the worker may still apply to (the seated ones live in «مهامي»).
    var open: [Placement] { placements.filter { $0.mySeat == nil } }
    /// «طلباتي»: applied or offered, not yet running.
    var pending: [Placement] {
        PlacementLogic.mine(placements).filter { !["ACTIVE", "PAUSED_UNPAID", "COMPLETED", "WITHDRAWN", "TERMINATED"].contains($0.mySeat?.status ?? "") }
    }
    var runningSeats: [Seat] { seats.filter { $0.isRunning } }
    /// The generated days' assignment ids, for the wage list (from the seats' calendars when loaded).
    var placementAssignmentIds: Set<String> { Set(seats.flatMap { ($0.days ?? []).map(\.assignmentId) }) }
}

// MARK: - «الرئيسية»: the placements the worker may see, above the day opportunities

struct WorkerPlacementsSection: View {
    @Bindable var model: WorkerPlacementsModel

    var body: some View {
        if PlacementsGate.enabled(), !model.open.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                Text("فرص عمل ممتدة").font(.wathb(17, .medium)).foregroundStyle(Brand.primary)
                ForEach(model.open) { p in
                    NavigationLink(value: WorkerRoute.placement(p.id)) { PlacementCard(placement: p) }.buttonStyle(.plain)
                }
                Divider()
            }
        }
    }
}

// MARK: - «طلباتي» / «مهامي» / «أجوري»

/// «طلباتي»: the placements applied to or offered; the offer is accepted from the seat's screen.
struct WorkerPlacementApplications: View {
    @Bindable var model: WorkerPlacementsModel

    var body: some View {
        if PlacementsGate.enabled(), !model.pending.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                Text("فرص العمل الممتدة").font(.wathb(17, .medium)).foregroundStyle(Brand.primary)
                ForEach(model.pending) { p in
                    VStack(alignment: .leading, spacing: 6) {
                        Text(p.title).font(.wathb(17, .medium))
                        Muted(p.businessName ?? "")
                        if let seat = p.mySeat, seat.status == "OFFERED" {
                            NoteBox(text: "عُرض عليك مقعد. اقبل العرض مرة واحدة أو ارفضه.")
                            NavigationLink("راجع الشروط واقبل", value: WorkerRoute.seat(seat.id)).buttonStyle(PrimaryButtonStyle())
                        } else if let seat = p.mySeat {
                            Muted("مقعدك: \(seat.statusDisplay ?? seat.status)")
                        } else if let app = p.myApplication {
                            Muted("طلبك: \(app.statusDisplay ?? app.status)")
                        }
                        NavigationLink("تفاصيل فرصة العمل الممتدة", value: WorkerRoute.placement(p.id)).font(.wathb(14, .medium))
                    }
                    .card()
                }
                Divider()
            }
        }
    }
}

/// «مهامي»: the seats whose days run, each opening its calendar; the generated days stay apart from the daily tasks.
struct WorkerPlacementSeats: View {
    @Bindable var model: WorkerPlacementsModel

    var body: some View {
        if PlacementsGate.enabled(), !model.runningSeats.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                Text("أيام فرص العمل الممتدة").font(.wathb(17, .medium)).foregroundStyle(Brand.primary)
                ForEach(model.runningSeats) { s in
                    NavigationLink(value: WorkerRoute.seat(s.id)) {
                        VStack(alignment: .leading, spacing: 4) {
                            HStack { Text(s.title).font(.wathb(17, .medium)); Spacer(); PlacementBadge() }
                            Muted("\(s.statusDisplay ?? s.status) · \((s.daysGenerated ?? 0).arabic) يومًا")
                            if s.status == "PAUSED_UNPAID" { NoteBox(text: "المقعد متوقف لتأخر أجر الفترة. افتح المقعد للتفاصيل.", error: true) }
                            else { Muted("افتح المقعد لتسجيل حضورك وإتمام يومك.") }
                        }
                        .card()
                    }
                    .buttonStyle(.plain)
                }
                Divider()
            }
        }
    }
}

/// «أجوري»: the period pays, each on its seat's screen (never day by day).
struct WorkerPeriodPays: View {
    @Bindable var model: WorkerPlacementsModel

    var body: some View {
        if PlacementsGate.enabled(), !model.seats.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                Text("أجور فرص العمل الممتدة").font(.wathb(17, .medium)).foregroundStyle(Brand.primary)
                Muted("يُدفع أجر فرصة العمل الممتدة عن الفترة كلها ويُؤكَّد مرة واحدة من صفحة المقعد.")
                ForEach(model.seats) { s in
                    NavigationLink("أجور \(s.title)", value: WorkerRoute.seat(s.id)).buttonStyle(OutlineButtonStyle())
                }
                Divider()
            }
        }
    }
}

// MARK: - one placement, as the worker sees it

struct PlacementDetailView: View {
    let placementId: Int
    @State private var model = WorkerPlacementsModel()
    @State private var applying = false
    @State private var coverNote = ""

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if model.loading {
                    LoadingView().frame(height: 300)
                } else if let p = model.placements.first(where: { $0.id == placementId }) {
                    Text(p.title).font(.wathb(22, .bold))
                    Muted((p.businessName ?? "") + ((p.programmeName ?? "").isEmpty ? "" : " · \(PlacementLogic.programmeLine(p.programmeName!))"))
                    PlacementTerms(placement: p)
                    if let d = p.description, !d.isEmpty { Text(d).font(.wathb(15)) }
                    Muted("فترة الدفع: \(PlacementsGate.rules().label("pay_period", p.payPeriod)) · مهلة الدفع \((p.payGraceDays ?? 3).arabic) أيام بعد نهايتها")
                    Divider()
                    if let seat = p.mySeat {
                        NoteBox(text: "مقعدك: \(seat.statusDisplay ?? seat.status)")
                        NavigationLink(seat.status == "OFFERED" ? "راجع العرض واقبله" : "افتح مقعدي", value: WorkerRoute.seat(seat.id)).buttonStyle(PrimaryButtonStyle())
                    } else if let app = p.myApplication, app.status == "PENDING" {
                        NoteBox(text: "طلبك قيد الانتظار لدى الجهة المستضيفة.")
                        Button("سحب الطلب") { model.withdrawApplication(p) }.buttonStyle(OutlineButtonStyle(color: Brand.error)).disabled(model.busy)
                    } else if let app = p.myApplication {
                        NoteBox(text: "طلبك: \(app.statusDisplay ?? app.status)")
                    } else if ["PUBLISHED", "RUNNING"].contains(p.status) {
                        Button("تقدّم لفرصة العمل الممتدة") { coverNote = ""; applying = true }.buttonStyle(PrimaryButtonStyle()).disabled(model.busy)
                    } else {
                        NoteBox(text: "فرصة العمل الممتدة هذه غير متاحة للتقدّم.")
                    }
                } else {
                    MessageView(message: model.error ?? "فرصة العمل غير موجودة أو غير متاحة.", isError: true) { Task { await model.load() } }
                }
            }
            .padding(16)
        }
        .background(Brand.background)
        .refreshable { await model.load() }
        .task { await model.load() }
        .navigationTitle(placementKind)
        .navigationBarTitleDisplayMode(.inline)
        .toast($model.toast)
        .alert("التقدّم لفرصة العمل الممتدة", isPresented: $applying) {
            TextField("كلمة للجهة المستضيفة (اختياري)", text: $coverNote)
            Button("تقدّم") { if let p = model.placements.first(where: { $0.id == placementId }) { model.apply(p, coverNote: coverNote) } }
            Button("إلغاء", role: .cancel) {}
        } message: {
            Text("تتقدّم مرة واحدة. إن اختارتك الجهة المستضيفة يصلك عرض مقعد تقبله مرة واحدة، وتُجمَّد شروطه ومحفظة أجرك للمقعد كله.")
        }
    }
}

// MARK: - the seat: the calendar, the absences, the period pays, the withdrawal

@MainActor
@Observable
final class SeatModel {
    var seat: Seat?
    var days: [SeatDay] = []
    var absences: SeatAbsences?
    var periodPays: [PeriodPay] = []
    var loading = true
    var error: String?
    var busy = false
    var toast: String?
    let client: any PlacementsClient

    init(client: any PlacementsClient = LivePlacementsClient()) { self.client = client }

    func load(_ id: Int) async {
        do {
            let s = try await client.seat(id)
            seat = s
            days = s.days ?? []
            absences = try? await client.seatAbsences(id)
            periodPays = (try? await client.periodPays(seat: id)) ?? []
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
        loading = false
    }

    func perform(_ id: Int, _ success: String, _ action: @escaping () async throws -> Void) {
        guard !busy else { return }
        busy = true
        Task {
            defer { busy = false }
            do { try await action(); if !success.isEmpty { toast = success } } catch { toast = error.localizedDescription }
            await load(id)
        }
    }

    func accept(_ id: Int) { perform(id, "قبلت المقعد") { _ = try await self.client.acceptSeat(id) } }
    func decline(_ id: Int) { perform(id, "رفضت العرض") { _ = try await self.client.declineSeat(id) } }
    func withdraw(_ id: Int, reason: String) async throws { _ = try await client.withdrawSeat(id, reason: reason); toast = "سُجِّل انسحابك"; await load(id) }
    func excuse(_ id: Int, absence: Int, kind: String, note: String) async throws {
        _ = try await client.excuse(absence, kind: kind, note: note); toast = "أُضيف العذر"; await load(id)
    }
    /// Call only after the worker passed Face ID, or with their password (one confirmation for the period).
    /// No toast on success: the period card itself says «أُكّد استلام أجر هذه الفترة», and a toast would cover «الانسحاب من المقعد».
    func confirmPeriod(_ id: Int, pay: Int, password: String?) {
        perform(id, "") { _ = try await self.client.confirmPeriod(pay, password: password) }
    }
    func reportPeriod(_ id: Int, pay: Int, category: String, description: String) async throws {
        _ = try await client.reportPeriod(pay, category: category, description: description); toast = "أُرسل بلاغك، ويحسمه مشرف وَثْب"; await load(id)
    }
    // host-side actions on the same seat
    func requestTermination(_ id: Int, reason: String) async throws {
        _ = try await client.requestTermination(seat: id, reason: reason); toast = "أُرسل طلب الإنهاء إلى المؤسسة"; await load(id)
    }
    func requestExtension(_ id: Int, pay: Int, reasonKind: String, until: String, note: String) async throws {
        _ = try await client.requestExtension(pay, reasonKind: reasonKind, until: until, note: note); toast = "أُرسل طلب التمديد"; await load(id)
    }
}

struct SeatView: View {
    let seatId: Int
    @State private var model = SeatModel()
    @State private var gate = AcknowledgeGate()
    @State private var withdrawing = false
    @State private var excusing: Absence?
    @State private var reporting: PeriodPay?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if model.loading {
                    LoadingView().frame(height: 300)
                } else if let seat = model.seat {
                    Text(seat.title).font(.wathb(22, .bold))
                    StatusBadge(text: seat.statusDisplay ?? seat.status, color: periodColor(seat.status == "PAUSED_UNPAID" ? "LATE" : "OPEN"))
                    if let m = PlacementLogic.seatMessage(seat, pays: model.periodPays) { NoteBox(text: m, error: seat.status == "PAUSED_UNPAID") }
                    SeatTerms(seat: seat)
                    if seat.status == "OFFERED" {
                        HStack(spacing: 8) {
                            Button("أقبل المقعد") { model.accept(seatId) }.buttonStyle(PrimaryButtonStyle())
                            Button("أرفض") { model.decline(seatId) }.buttonStyle(OutlineButtonStyle(color: Brand.error))
                        }
                        .disabled(model.busy)
                        Muted("القبول مرة واحدة: تُجمَّد الشروط ومحفظة الأجر للمقعد كله.")
                    }
                    if (model.absences?.terminationRequests ?? []).contains(where: { $0.status == "PENDING" }) {
                        NoteBox(text: "طلبت الجهة المستضيفة إنهاء مقعدك بعد غياب متتالٍ بلا عذر، ويقرر فيه مدير البرنامج في المؤسسة. يستمر المقعد حتى القرار.", error: true)
                    }
                    Divider()
                    Text("أيام العمل").font(.wathb(17, .medium))
                    if model.days.isEmpty {
                        // no day yet: the first working day, so the screen is not empty before the start
                        if ["ACCEPTED", "ACTIVE", "PAUSED_UNPAID", "OFFERED"].contains(seat.status) { Muted(PlacementLogic.firstDayLine(seat)) }
                        else { Muted("لا أيام عمل لهذا المقعد.") }
                    } else {
                        Muted("حضر: سجّلت حضورك. أتمّ: ضغطت «أتممت يوم عملي». مسجَّل: أكّدته الجهة المستضيفة ويُدفع مع الفترة. موثّق: أكّدت استلام أجره.")
                        ForEach(model.days.sorted { $0.workDate > $1.workDate }) { day in
                            SeatDayRow(day: day,
                                       onOpen: { openDay = day.assignmentId },
                                       onExcuse: day.absence.flatMap { a in a.isExcused ? nil : { excusing = a } })
                        }
                    }
                    if !model.periodPays.isEmpty {
                        Divider()
                        Text("أجور الفترات").font(.wathb(17, .medium))
                        ForEach(model.periodPays.sorted { $0.periodStart > $1.periodStart }) { pp in
                            PeriodPayCard(pay: pp, viewer: .worker) {
                                if pp.awaitsWorker {
                                    Button("تأكيد استلام الأجر") { gate.request(String(pp.id)) }.buttonStyle(PrimaryButtonStyle())
                                    Button("أبلغ عن مشكلة في الأجر") { reporting = pp }.buttonStyle(OutlineButtonStyle(color: Brand.error))
                                }
                            }
                            .disabled(model.busy)
                        }
                    }
                    if seat.isRunning {
                        Divider()
                        Button("الانسحاب من المقعد") { withdrawing = true }.buttonStyle(OutlineButtonStyle(color: Brand.error)).disabled(model.busy)
                    }
                } else {
                    MessageView(message: model.error ?? "المقعد غير موجود.", isError: true) { Task { await model.load(seatId) } }
                }
            }
            .padding(16)
        }
        .background(Brand.background)
        .refreshable { await model.load(seatId) }
        .task { await model.load(seatId) }
        .navigationTitle("مقعدي في فرصة العمل الممتدة")
        .navigationBarTitleDisplayMode(.inline)
        .toast($model.toast)
        .acknowledgeGate(gate) { id, password in if let pay = Int(id) { model.confirmPeriod(seatId, pay: pay, password: password) } }
        .navigationDestination(item: $openDay) { id in AssignmentLoaderView(id: id) { AssignmentDetailView(initial: $0) } }
        .sheet(isPresented: $withdrawing) {
            ReasonSheet(title: "الانسحاب من المقعد", message: "يتوقف المقعد فورًا. أيامك المسجَّلة تبقى مستحقة وتُدفع في موعد الفترة. يُبلَّغ الجهة المستضيفة والمؤسسة.",
                        confirmLabel: "انسحب") { try await model.withdraw(seatId, reason: $0) }
        }
        .sheet(item: $excusing) { a in ExcuseSheet { kind, note in try await model.excuse(seatId, absence: a.id, kind: kind, note: note) } }
        .sheet(item: $reporting) { pp in ReportPeriodSheet(pay: pp) { c, d in try await model.reportPeriod(seatId, pay: pp.id, category: c, description: d) } }
    }

    @State private var openDay: String?
}

/// The seat's frozen terms: dates, working days, hours, the daily wage, the pay period with its grace, the wallet.
struct SeatTerms: View {
    let seat: Seat
    var body: some View {
        let t = seat.termsSnapshot ?? [:]
        let term = { (key: String) in PlacementLogic.seatTerm(seat, key) }
        VStack(alignment: .leading, spacing: 4) {
            if !term("start_date").isEmpty, !term("end_date").isEmpty {
                Muted("من \(ArabicFormat.date(term("start_date"))) إلى \(ArabicFormat.date(term("end_date")))")
            }
            let weekdays = PlacementLogic.seatWeekdays(seat)
            if !weekdays.isEmpty { Muted("أيام العمل: \(PlacementLogic.weekdayNames(weekdays))") }
            if !term("start_time").isEmpty, !term("end_time").isEmpty {
                Muted("الساعات: \(ArabicFormat.time(term("start_time"))) إلى \(ArabicFormat.time(term("end_time")))")
            }
            if case .number(let wage)? = t["daily_wage"] {
                Text("الأجر اليومي: \(Int(wage).shekels)").font(.wathb(17, .medium)).foregroundStyle(Brand.primary)
            }
            if !term("pay_period").isEmpty {
                let grace = PlacementLogic.seatGraceDays(seat).map { " · مهلة الدفع \($0.arabic) أيام بعد نهايتها" } ?? ""
                Muted("فترة الدفع: \(PlacementsGate.rules().label("pay_period", term("pay_period")))\(grace)")
            }
            if let last4 = seat.payeeWalletLast4, !last4.isEmpty { Muted("محفظة الأجر المجمّدة: \("•••• \(last4)".ltrIsolated)") }
        }
    }
}
