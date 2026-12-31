import SwiftUI

/// «فرص العمل الممتدة» as the host (the business) sees them (docs/PLACEMENTS.md, section 14). Every section renders
/// nothing unless the server's rules carry `placements`.

@MainActor
@Observable
final class HostPlacementsModel {
    var placements: [Placement] = []
    var periodPays: [PeriodPay] = []
    var loading = true
    var error: String?
    let client: any PlacementsClient

    init(client: any PlacementsClient = LivePlacementsClient()) { self.client = client }

    func load() async {
        guard PlacementsGate.enabled() else { loading = false; return }
        do { placements = try await client.placements(); error = nil } catch { self.error = error.localizedDescription }
        loading = false
    }

    /// «الأجور»: the period pays across the seats, the ones to transfer first.
    func loadPeriodPays() async {
        guard PlacementsGate.enabled() else { return }
        if let pays = try? await client.periodPays(seat: nil) {
            periodPays = pays.sorted { a, b in
                if a.payable != b.payable { return a.payable }
                return a.effectiveDueDate < b.effectiveDueDate
            }
        }
    }
}

// MARK: - «فرص العمل»: the host's placements, above its day opportunities

struct HostPlacementsSection: View {
    @Bindable var model: HostPlacementsModel

    var body: some View {
        if PlacementsGate.enabled() {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text("فرص العمل الممتدة").font(.wathb(17, .medium)).foregroundStyle(Brand.primary)
                    Spacer()
                    NavigationLink("نشر فرصة عمل ممتدة", value: BusinessRoute.createPlacement).font(.wathb(14, .medium))
                }
                if model.placements.isEmpty, !model.loading {
                    Muted("لا فرص عمل ممتدة بعد. تُنشر داخل برنامج تشغيل ممتد تشارك فيه منشأتك.")
                }
                ForEach(model.placements) { p in
                    NavigationLink(value: BusinessRoute.hostPlacement(p.id)) {
                        VStack(alignment: .leading, spacing: 4) {
                            HStack(alignment: .top) {
                                Text(p.title).font(.wathb(17, .medium))
                                Spacer()
                                StatusBadge(text: p.statusDisplay ?? p.status, color: periodColor(p.status == "CANCELLED" ? "LATE" : "OPEN"))
                            }
                            Muted("من \(ArabicFormat.date(p.startDate)) إلى \(ArabicFormat.date(p.endDate)) · المقاعد \((p.seatsHeld ?? 0).arabic) / \((p.seatCount ?? 1).arabic)")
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

// MARK: - «الأجور»: the period pays, each paid with one transfer

struct HostPeriodPaysSection: View {
    @Bindable var model: HostPlacementsModel

    var body: some View {
        let shown = model.periodPays.filter { $0.status != "VERIFIED" }
        if PlacementsGate.enabled(), !shown.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                Text("أجور فرص العمل الممتدة").font(.wathb(17, .medium)).foregroundStyle(Brand.primary)
                Muted("يُدفع أجر الفترة كاملًا بتحويل واحد ورقم عملية واحد، لا يومًا بيوم.")
                ForEach(shown) { pp in
                    PeriodPayCard(pay: pp) {
                        Muted(pp.title)
                        if pp.payable { NavigationLink("تحويل أجر الفترة", value: BusinessRoute.periodPay(pp.id)).buttonStyle(PrimaryButtonStyle()) }
                        else { NavigationLink("تفاصيل الفترة", value: BusinessRoute.periodPay(pp.id)).font(.wathb(14, .medium)) }
                    }
                }
                Divider()
            }
        }
    }
}

// MARK: - posting a placement inside a programme

struct PlacementCreateView: View {
    @Environment(BusinessNav.self) private var nav
    @State private var title = ""
    @State private var description = ""
    @State private var city = ""
    @State private var address = ""
    @State private var speciality = ""
    @State private var startDate = Date()
    @State private var endDate = Calendar.current.date(byAdding: .month, value: 3, to: Date()) ?? Date()
    @State private var weekdays: Set<Int> = [6, 0, 1, 2, 3]
    @State private var start = Self.time(hour: 8)
    @State private var end = Self.time(hour: 15)
    @State private var wage = ""
    @State private var seats = "1"
    @State private var busy = false
    @State private var error: String?
    private let client: any PlacementsClient = LivePlacementsClient()

    var body: some View {
        let specialities = PlacementsGate.rules().options("speciality")
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Muted("تُنشر داخل برنامج التشغيل الممتد الذي تشارك فيه منشأتك، ضمن مدته وحدود ساعاته. الأجر يومي؛ يُدفع عن الفترة كاملة بعد نهايتها.")
                FormField(label: "عنوان فرصة العمل الممتدة", text: $title)
                FormField(label: "الوصف", text: $description)
                if !specialities.isEmpty {
                    Text("التخصص").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
                    Picker("التخصص", selection: $speciality) {
                        Text("بلا").tag("")
                        ForEach(specialities, id: \.0) { Text($0.1).tag($0.0) }
                    }
                    .pickerStyle(.menu)
                }
                FormField(label: "المدينة", text: $city, contentType: .addressCity)
                FormField(label: "العنوان", text: $address)
                DatePicker("تاريخ البداية", selection: $startDate, displayedComponents: .date)
                DatePicker("تاريخ النهاية", selection: $endDate, in: startDate..., displayedComponents: .date)
                Text("أيام العمل في الأسبوع").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
                HStack(spacing: 6) {
                    ForEach(PlacementLogic.weekOrder, id: \.self) { d in
                        let name = PlacementLogic.weekdays.first { $0.0 == d }?.1 ?? ""
                        Button(name) { if weekdays.contains(d) { weekdays.remove(d) } else { weekdays.insert(d) } }
                            .font(.wathb(12, .medium))
                            .padding(.horizontal, 6).padding(.vertical, 6)
                            .background(weekdays.contains(d) ? Brand.primary.opacity(0.15) : Brand.border.opacity(0.4), in: RoundedRectangle(cornerRadius: 8))
                            .foregroundStyle(weekdays.contains(d) ? Brand.primary : .primary)
                    }
                }
                DatePicker("وقت البدء", selection: $start, displayedComponents: .hourAndMinute)
                DatePicker("وقت الانتهاء", selection: $end, displayedComponents: .hourAndMinute)
                FormField(label: "الأجر اليومي (بالشيكل)", text: $wage, keyboard: .numberPad, arabicDigits: true)
                FormField(label: "عدد المقاعد", text: $seats, keyboard: .numberPad, arabicDigits: true)
                if let w = Int(wage.asciiDigits), w > 0 {
                    Muted("تقدير شهري للاطلاع فقط: \((w * weekdays.count * 52 / 12).arabic) ₪")
                }
                if let error { Text(error).font(.wathb(14)).foregroundStyle(Brand.error) }
                LoadingButton(title: "حفظ المسودة", loading: busy, action: submit)
                Muted("تُحفظ مسودة أولًا، ثم تُنشر من صفحتها فتراها العاملات والعمال على قائمة البرنامج.")
            }
            .font(.wathb(15))
            .environment(\.locale, .arabicDigits)
            .padding(16)
        }
        .background(Brand.background)
        .navigationTitle("نشر فرصة عمل ممتدة")
        .navigationBarTitleDisplayMode(.inline)
    }

    private static func time(hour: Int) -> Date {
        Calendar.current.date(bySettingHour: hour, minute: 0, second: 0, of: Date()) ?? Date()
    }

    private func format(_ date: Date, _ pattern: String) -> String {
        let f = DateFormatter(); f.calendar = Calendar(identifier: .gregorian); f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = pattern; return f.string(from: date)
    }

    private func submit() {
        let startIso = format(startDate, "yyyy-MM-dd"), endIso = format(endDate, "yyyy-MM-dd")
        let from = format(start, "HH:mm"), to = format(end, "HH:mm")
        let days = Array(weekdays).sorted()
        let wageIls = Int(wage.asciiDigits), seatCount = Int(seats.asciiDigits)
        if let problem = PlacementLogic.placementFormError(title: title, startDate: startIso, endDate: endIso, weekdays: days,
                                                           startTime: from, endTime: to, wageIls: wageIls, seats: seatCount) {
            error = problem; return
        }
        error = nil
        busy = true
        Task {
            defer { busy = false }
            do {
                let p = try await client.createPlacement(PlacementCreateRequest(
                    title: title.trimmed, description: description.trimmed, speciality: speciality.isEmpty ? nil : speciality,
                    locationAddress: address.trimmed, locationCity: city.trimmed, startDate: startIso, endDate: endIso,
                    workingWeekdays: days, startTime: from, endTime: to, dailyWage: wageIls! * 100, seatCount: seatCount!))
                nav.back()
                nav.open(.hostPlacement(p.id))
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}

// MARK: - one placement as its host sees it: terms, applicants, seats

@MainActor
@Observable
final class HostPlacementModel {
    var placement: Placement?
    var applications: [PlacementApplication] = []
    var seats: [Seat] = []
    var loading = true
    var error: String?
    var busy = false
    var toast: String?
    let client: any PlacementsClient

    init(client: any PlacementsClient = LivePlacementsClient()) { self.client = client }

    func load(_ id: Int) async {
        do {
            placement = try await client.placement(id)
            applications = (try? await client.applications(id)) ?? []
            seats = (try? await client.placementSeats(id)) ?? []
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
            do { try await action(); toast = success } catch { toast = error.localizedDescription }
            await load(id)
        }
    }

    func publish(_ id: Int) { perform(id, "نُشرت فرصة العمل الممتدة") { _ = try await self.client.publishPlacement(id) } }
    func cancel(_ id: Int, reason: String) async throws { _ = try await client.cancelPlacement(id, reason: reason); toast = "أُلغيت"; await load(id) }
    func offer(_ id: Int, _ app: Int) { perform(id, "عُرض المقعد على العامل") { _ = try await self.client.offer(placement: id, application: app) } }
    func reject(_ id: Int, _ app: Int) { perform(id, "رُفض الطلب") { _ = try await self.client.reject(placement: id, application: app) } }
}

struct HostPlacementView: View {
    let placementId: Int
    @State private var model = HostPlacementModel()
    @State private var cancelling = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if model.loading {
                    LoadingView().frame(height: 300)
                } else if let p = model.placement {
                    Text(p.title).font(.wathb(22, .bold))
                    StatusBadge(text: p.statusDisplay ?? p.status, color: periodColor(p.status == "CANCELLED" ? "LATE" : "OPEN"))
                    PlacementTerms(placement: p)
                    if p.status == "DRAFT" {
                        Button("نشر فرصة العمل الممتدة") { model.publish(placementId) }.buttonStyle(PrimaryButtonStyle()).disabled(model.busy)
                        Muted("بعد النشر تراها العاملات والعمال على قائمة البرنامج ويتقدّمون لها.")
                    }
                    if ["DRAFT", "PUBLISHED"].contains(p.status) {
                        Button("إلغاء الفرصة") { cancelling = true }.buttonStyle(OutlineButtonStyle(color: Brand.error)).disabled(model.busy)
                    }
                    Divider()
                    Text("المتقدّمون").font(.wathb(17, .medium))
                    if model.applications.isEmpty { Muted("لا طلبات بعد.") }
                    ForEach(model.applications) { a in
                        VStack(alignment: .leading, spacing: 4) {
                            HStack(alignment: .top) {
                                Text((a.workerName ?? "").isEmpty ? "عامل" : a.workerName!).font(.wathb(15, .medium))
                                Spacer()
                                StatusBadge(text: a.statusDisplay ?? a.status, color: periodColor(a.status == "REJECTED" ? "LATE" : a.status == "OFFERED" ? "AWAITING_ACK" : "OPEN"))
                            }
                            if let note = a.coverNote, !note.isEmpty { Muted(note) }
                            if a.status == "PENDING" {
                                HStack(spacing: 8) {
                                    Button("عرض مقعد") { model.offer(placementId, a.id) }.buttonStyle(PrimaryButtonStyle())
                                        .disabled(model.busy || (p.seatsHeld ?? 0) >= (p.seatCount ?? 1))
                                    Button("رفض") { model.reject(placementId, a.id) }.buttonStyle(OutlineButtonStyle()).disabled(model.busy)
                                }
                            }
                        }
                        .card()
                    }
                    Divider()
                    Text("المقاعد").font(.wathb(17, .medium))
                    if model.seats.isEmpty { Muted("لا مقاعد بعد.") }
                    ForEach(model.seats) { s in
                        NavigationLink(value: BusinessRoute.hostSeat(s.id)) {
                            VStack(alignment: .leading, spacing: 4) {
                                HStack(alignment: .top) {
                                    Text((s.workerName ?? "").isEmpty ? "عامل" : s.workerName!).font(.wathb(15, .medium))
                                    Spacer()
                                    StatusBadge(text: s.statusDisplay ?? s.status, color: periodColor(s.status == "PAUSED_UNPAID" ? "LATE" : "OPEN"))
                                }
                                Muted("أيام أُنشئت \((s.daysGenerated ?? 0).arabic) · غياب \((s.daysAbsent ?? 0).arabic)")
                            }
                            .card()
                        }
                        .buttonStyle(.plain)
                    }
                } else {
                    MessageView(message: model.error ?? "غير موجود", isError: true) { Task { await model.load(placementId) } }
                }
            }
            .padding(16)
        }
        .background(Brand.background)
        .refreshable { await model.load(placementId) }
        .task { await model.load(placementId) }
        .navigationTitle(placementKind)
        .navigationBarTitleDisplayMode(.inline)
        .toast($model.toast)
        .sheet(isPresented: $cancelling) {
            ReasonSheet(title: "إلغاء فرصة العمل الممتدة", message: "تُلغى قبل بدايتها وقبل قبول أي مقعد.", confirmLabel: "إلغاء الفرصة", required: false) {
                try await model.cancel(placementId, reason: $0)
            }
        }
    }
}

// MARK: - the seat as its host sees it: confirm days, absences, termination, the period's pay

struct HostSeatView: View {
    let seatId: Int
    @State private var model = SeatModel()
    @State private var terminating = false
    @State private var extending: PeriodPay?
    @State private var openDay: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if model.loading {
                    LoadingView().frame(height: 300)
                } else if let seat = model.seat {
                    Text(seat.title).font(.wathb(22, .bold))
                    Text("العامل: \((seat.workerName ?? "").isEmpty ? "عامل" : seat.workerName!)").font(.wathb(16))
                    StatusBadge(text: seat.statusDisplay ?? seat.status, color: periodColor(seat.status == "PAUSED_UNPAID" ? "LATE" : "OPEN"))
                    if seat.status == "PAUSED_UNPAID" {
                        NoteBox(text: "المقعد متوقف لتأخر أجر الفترة. سجّل الدفع ليستأنف العامل عمله؛ الأيام الفائتة أثناء التوقف لا تُحتسب.", error: true)
                    }
                    if let r = seat.endReason, !r.isEmpty { NoteBox(text: r) }
                    if seat.status == "OFFERED" { Muted("العرض بانتظار ردّ العامل.") }
                    if !model.days.isEmpty {
                        Divider()
                        Text("أيام العمل").font(.wathb(17, .medium))
                        Muted("افتح اليوم لتأكيد إتمامه. أجر الأيام المسجَّلة يُدفع عن الفترة كاملة.")
                        ForEach(model.days.sorted { $0.workDate > $1.workDate }) { day in
                            SeatDayRow(day: day, onOpen: { openDay = day.assignmentId })
                        }
                    }
                    if let a = model.absences, let list = a.absences, !list.isEmpty {
                        Divider()
                        Text("الغياب").font(.wathb(17, .medium))
                        ForEach(list) { ab in
                            Muted("\(ArabicFormat.date(ab.workDate)): " + (ab.isExcused ? "بعذر (\(ab.excuseKindDisplay ?? "")\((ab.excuseNote ?? "").isEmpty ? "" : "، \(ab.excuseNote!)"))" : "بلا عذر"))
                        }
                        Muted("غياب متتالٍ بلا عذر: \((a.unexcusedStreak ?? []).count.arabic) من \((a.absenceThresholdDays ?? 3).arabic) يلزم لطلب الإنهاء.")
                        ForEach(a.terminationRequests ?? []) { r in
                            Muted("طلب إنهاء \(ArabicFormat.date(r.createdAt)): \(r.statusDisplay ?? r.status)" + ((r.decisionNote ?? "").isEmpty ? "" : " · \(r.decisionNote!)"))
                        }
                        if a.mayRequestTermination == true {
                            Button("طلب إنهاء المقعد") { terminating = true }.buttonStyle(OutlineButtonStyle(color: Brand.error)).disabled(model.busy)
                        }
                    }
                    if !model.periodPays.isEmpty {
                        Divider()
                        Text("أجور الفترات").font(.wathb(17, .medium))
                        ForEach(model.periodPays.sorted { $0.periodStart > $1.periodStart }) { pp in
                            PeriodPayCard(pay: pp) {
                                if pp.payable { NavigationLink("تحويل أجر الفترة", value: BusinessRoute.periodPay(pp.id)).buttonStyle(PrimaryButtonStyle()) }
                                if pp.canAskExtension { Button("طلب تمديد موعد الدفع") { extending = pp }.buttonStyle(OutlineButtonStyle()) }
                                if pp.status == "DISPUTED" || pp.awaitsWorker { NavigationLink("تفاصيل الفترة", value: BusinessRoute.periodPay(pp.id)).font(.wathb(14, .medium)) }
                            }
                            .disabled(model.busy)
                        }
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
        .navigationTitle("مقعد في فرصة عمل ممتدة")
        .navigationBarTitleDisplayMode(.inline)
        .toast($model.toast)
        .navigationDestination(item: $openDay) { id in AssignmentLoaderView(id: id) { BusinessAssignmentDetailView(initial: $0) } }
        .sheet(isPresented: $terminating) {
            ReasonSheet(title: "طلب إنهاء المقعد", message: "يُرسل الطلب إلى المؤسسة ويقرر فيه مدير البرنامج. الجهة المستضيفة لا تنهي المقعد بنفسها، ويستمر المقعد حتى القرار.",
                        confirmLabel: "إرسال الطلب", required: false) { try await model.requestTermination(seatId, reason: $0) }
        }
        .sheet(item: $extending) { pp in
            ExtensionRequestSheet(pay: pp) { kind, until, note in try await model.requestExtension(seatId, pay: pp.id, reasonKind: kind, until: until, note: note) }
        }
    }
}

// MARK: - «أجر الفترة»: one transfer, one transaction number

@MainActor
@Observable
final class PeriodPayModel {
    var pay: PeriodPay?
    var loading = true
    var error: String?
    var busy = false
    var toast: String?
    let client: any PlacementsClient

    init(client: any PlacementsClient = LivePlacementsClient()) { self.client = client }

    func load(_ id: Int) async {
        do { pay = try await client.periodPay(id); error = nil } catch { self.error = error.localizedDescription }
        loading = false
    }

    func declare(_ id: Int, reference: String) {
        guard !busy else { return }
        busy = true
        Task {
            defer { busy = false }
            do { pay = try await client.declarePeriod(id, reference: reference); toast = "سُجِّل الدفع، وبانتظار تأكيد العامل" }
            catch { toast = error.localizedDescription }
        }
    }

    func requestExtension(_ id: Int, reasonKind: String, until: String, note: String) async throws {
        _ = try await client.requestExtension(id, reasonKind: reasonKind, until: until, note: note); toast = "أُرسل طلب التمديد"; await load(id)
    }

    /// The admin settles a disputed period (all its days at once).
    func settle(_ id: Int, action: String, notes: String) async throws {
        pay = try await client.settlePeriod(id, action: action, notes: notes); toast = "تم تحديث النزاع بنجاح"
    }
}

struct PeriodPayView: View {
    let periodPayId: Int
    @State private var model = PeriodPayModel()
    @State private var reference = ""
    @State private var confirming = false
    @State private var extending = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if model.loading {
                    LoadingView().frame(height: 300)
                } else if let pay = model.pay {
                    PeriodPayCard(pay: pay)
                    Text("الأيام").font(.wathb(17, .medium))
                    ForEach(pay.days ?? []) { d in
                        HStack {
                            Text(ArabicFormat.date(d.workDate)).font(.wathb(15))
                            Spacer()
                            Muted("\((d.amountDisplay ?? "").arabicAmount) · \(d.wageStatusDisplay ?? d.wageStatus ?? "")" + (d.dispute.map { " · نزاع: \($0.statusDisplay ?? $0.status)" } ?? ""))
                        }
                    }
                    Divider()
                    if pay.payable {
                        Text("تحويل أجر الفترة").font(.wathb(17, .medium))
                        let wallet = (pay.payeeWalletLast4 ?? "").isEmpty ? "" : " (•••• \(pay.payeeWalletLast4!.arabicDigits)، \(ArabicFormat.paymentMethod(pay.payeeWalletProvider)))"
                        Muted("حوّل المبلغ كاملًا من محفظتك إلى محفظة العامل المجمّدة للمقعد\(wallet)، ثم سجّل رقم العملية هنا. يُعلَن الدفع عن أيام الفترة كلها بعملية واحدة.")
                        FormField(label: "رقم العملية", text: $reference)
                        Button("حوّلت أجر الفترة") { confirming = true }.buttonStyle(PrimaryButtonStyle()).disabled(model.busy || reference.isBlank)
                        if pay.canAskExtension { Button("طلب تمديد موعد الدفع") { extending = true }.buttonStyle(OutlineButtonStyle()).disabled(model.busy) }
                    } else if pay.awaitsWorker {
                        NoteBox(text: "سُجِّل الدفع برقم العملية \((pay.transactionReference ?? "").arabicDigits). بانتظار تأكيد العامل مرة واحدة عن الفترة كلها.")
                    } else if pay.status == "DISPUTED" {
                        NoteBox(text: "أبلغ العامل أن الأجر ناقص أو لم يصل. يحسم مشرف وَثْب نزاع أيام الفترة.", error: true)
                    } else if pay.status == "VERIFIED" {
                        NoteBox(text: "أكّد العامل استلام أجر الفترة. أيامها الآن موثّقة.")
                    } else if pay.status == "OPEN" {
                        NoteBox(text: "الفترة جارية: يُجمع أجر أيامها المسجَّلة، وتُغلق بعد نهايتها.")
                    }
                } else {
                    MessageView(message: model.error ?? "غير موجود", isError: true) { Task { await model.load(periodPayId) } }
                }
            }
            .padding(16)
        }
        .background(Brand.background)
        .refreshable { await model.load(periodPayId) }
        .task { await model.load(periodPayId) }
        .navigationTitle("أجر الفترة")
        .navigationBarTitleDisplayMode(.inline)
        .toast($model.toast)
        .alert("حوّلت أجر الفترة", isPresented: $confirming) {
            Button("تأكيد") { model.declare(periodPayId, reference: reference) }
            Button("إلغاء", role: .cancel) {}
        } message: {
            Text("تؤكد أنك حوّلت \((model.pay?.amountDisplay ?? "").arabicAmount) كاملًا إلى محفظة العامل برقم العملية \(reference.trimmed.arabicDigits). يصل العامل إشعار ليؤكد الاستلام مرة واحدة عن الفترة كلها.")
        }
        .sheet(isPresented: $extending) {
            if let pay = model.pay {
                ExtensionRequestSheet(pay: pay) { kind, until, note in try await model.requestExtension(periodPayId, reasonKind: kind, until: until, note: note) }
            }
        }
    }
}
