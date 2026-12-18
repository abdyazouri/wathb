import SwiftUI

/// «رصيد البرنامج» on a «وَثْب يدفع عنكم» programme (admin): what the institution transferred, what Wathb paid the
/// businesses, what went back, and the actions: a transfer in, a return, keeping the rest for the next programme,
/// carrying it there, cancelling before the start, voiding a mistake.
struct WathbMoneySection: View {
    let programme: ProgrammeInfo
    let reloadToken: Int
    @State private var data: WathbMoney?
    @State private var error: String?
    @State private var toast: String?
    @State private var entrySheet: EntryKind?
    @State private var keeping = false
    @State private var carrying = false
    @State private var cancelling = false
    @State private var voiding: WathbMoney.Entry?

    enum EntryKind: String, Identifiable {
        case incoming, returns
        var id: String { rawValue }
        var title: String { self == .incoming ? "تسجيل تحويل وارد" : "تسجيل إعادة إلى المؤسسة" }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            SectionHeading(title: "رصيد البرنامج")
            if let data {
                if let notice = data.notice {
                    Note(text: notice, background: data.balance.overdue ? Brand.errorContainer : Brand.note)
                }
                if data.balance.fundedOn == nil && data.balance.cancelledOn == nil {
                    Note(text: "لا يجري البرنامج حتى يغطي الوارد الميزانية (\(data.balance.budget.display)).",
                         background: Brand.note)
                }
                numbers(data.balance)
                actions(data.balance)
                NavigationLink { DailyPaymentsView(programmeId: programme.id) } label: {
                    Label("الدفع اليومي لهذا البرنامج", systemImage: "calendar.badge.checkmark")
                }
                .font(.wathb(15, .medium))
                if !data.entries.isEmpty {
                    Text("القيود").font(.wathb(15, .bold)).padding(.top, 4)
                    ForEach(data.entries) { entryRow($0) }
                }
                if !data.payments.isEmpty {
                    Text("دفعات وَثْب للمنشآت").font(.wathb(15, .bold)).padding(.top, 4)
                    ForEach(data.payments) { p in
                        VStack(alignment: .leading, spacing: 2) {
                            Text("\(p.business.name) · \(ArabicFormat.date(p.workDate))").font(.wathb(14, .medium))
                            Text("\(p.amount.display) · \(p.workers.arabic) عمال · \(p.reference) · \(p.businessStatusDisplay)")
                                .font(.wathb(13)).foregroundStyle(Brand.muted)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .card()
                    }
                }
                Text(data.balance.feeLine).font(.wathb(12)).foregroundStyle(Brand.muted)
            } else if let error {
                MessageView(message: error, isError: true) { Task { await load() } }
            } else {
                WakingLoadingView().frame(minHeight: 120)
            }
        }
        .task(id: reloadToken) { await load() }
        .toast($toast)
        .sheet(item: $entrySheet) { kind in
            MoneyEntrySheet(title: kind.title, suggested: kind == .returns ? data?.balance.returnable.amount : nil) { r in
                data = kind == .incoming ? try await API.recordIncoming(programme.id, r)
                    : try await API.recordReturn(programme.id, r)
                toast = kind == .incoming ? "سُجّل التحويل، وأُبلغت المؤسسة" : "سُجّلت الإعادة، وأُبلغت المؤسسة"
            }
        }
        .sheet(isPresented: $keeping) {
            NotesSheet(title: "إبقاء المتبقي للبرنامج القادم",
                       message: "بطلب كتابي من المؤسسة. يبقى المتبقي محجوزًا حتى تنقله إلى برنامجها القادم أو تعيده.") { _, note in
                data = try await API.keepForNext(programme.id, note: note)
                toast = "سُجّل الطلب"
            }
        }
        .sheet(isPresented: $carrying) {
            CarrySheet(programme: programme, amount: data?.balance.returnable.amount ?? 0) { to, amount in
                data = try await API.carry(programme.id, to: to, amount: amount)
                toast = "نُقل المبلغ، وأُبلغت المؤسسة"
            }
        }
        .sheet(isPresented: $cancelling) {
            NotesSheet(title: "إلغاء البرنامج قبل بدايته",
                       message: AppRules.text("wathb_cancel_admin", "لا تُدعم أي فرصة عمل فيه، ويُعاد كل ما وصل خلال ١٤ يومًا من اليوم.")) { _, note in
                data = try await API.cancelProgramme(programme.id, note: note)
                toast = "أُلغي البرنامج"
            }
        }
        .sheet(item: $voiding) { entry in
            NotesSheet(title: "إلغاء قيد خاطئ", message: "لا يُحذف القيد، بل يُلغى ولا يُحسب، وتصل المؤسسة رسالة تصحيح.",
                       subtitle: "\(entry.kindDisplay): \(entry.amount.display)") { _, reason in
                data = try await API.voidMoneyEntry(programme.id, entry: entry.id, reason: reason)
                toast = "أُلغي القيد"
            }
        }
    }

    private func numbers(_ b: WathbMoney.Balance) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            DetailRow(label: "الميزانية", value: b.budget.display)
            DetailRow(label: "الوارد من المؤسسة", value: b.incoming.display)
            DetailRow(label: "المدفوع للمنشآت", value: b.paid.display)
            DetailRow(label: "المُعاد", value: b.returned.display)
            if b.carriedOut.amount > 0 { DetailRow(label: "المنقول للبرنامج القادم", value: b.carriedOut.display) }
            DetailRow(label: "في الرصيد الآن", value: b.held.display)
            DetailRow(label: "قد تكلّفه الأيام المفتوحة", value: b.openDays.display)
            if b.heldForDisputes.amount > 0 { DetailRow(label: "منه محجوز لاعتراضات", value: b.heldForDisputes.display) }
            DetailRow(label: "يمكن إعادته الآن", value: b.returnable.display)
            if let funded = b.fundedOn { DetailRow(label: "مموَّل منذ", value: ArabicFormat.date(funded)) }
            DetailRow(label: "آخر موعد للإعادة", value: ArabicFormat.date(b.returnDeadline))
        }
        .card()
    }

    @ViewBuilder private func actions(_ b: WathbMoney.Balance) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Button("تسجيل تحويل وارد") { entrySheet = .incoming }
            if b.returnable.amount > 0 {
                Button("تسجيل إعادة") { entrySheet = .returns }
                Button("نقل إلى البرنامج القادم") { carrying = true }
                if b.keepForNext == nil { Button("طلب إبقاء للبرنامج القادم") { keeping = true } }
            }
            // A newer server sends can_cancel: the programme page shows the one «إلغاء البرنامج قبل بدايته» then.
            if !programme.showsCancel && programme.stage == "BEFORE_START" && b.cancelledOn == nil {
                Button("إلغاء البرنامج قبل بدايته", role: .destructive) { cancelling = true }
            }
        }
        .font(.wathb(15, .medium))
    }

    private func entryRow(_ e: WathbMoney.Entry) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack {
                Text(e.kindDisplay).font(.wathb(14, .medium))
                Spacer()
                Text(e.amount.display).font(.wathb(14, .bold)).foregroundStyle(e.voided ? Brand.muted : Brand.primary)
                    .strikethrough(e.voided)
            }
            Text([ArabicFormat.date(e.onDate), e.reference, e.otherProgramme?.name ?? "", e.note]
                    .filter { !$0.isEmpty }.joined(separator: " · "))
                .font(.wathb(13)).foregroundStyle(Brand.muted)
            if e.voided {
                Text("أُلغي: \(e.voidReason)").font(.wathb(13)).foregroundStyle(Brand.error)
            } else {
                Button("إلغاء القيد") { voiding = e }.font(.wathb(13))
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .card()
    }

    private func load() async {
        do { data = try await API.wathbMoney(programme.id); error = nil }
        catch { if data == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }
}

/// A transfer in or a return: amount in shekels, date, the transfer reference, a note.
struct MoneyEntrySheet: View {
    let title: String
    var suggested: Int?
    let onSave: (MoneyEntryRequest) async throws -> Void
    @State private var shekels = ""
    @State private var date = Date()
    @State private var reference = ""
    @State private var note = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    ShekelField(label: "المبلغ", text: $shekels)
                    DatePicker("التاريخ", selection: $date, in: ...Date(), displayedComponents: .date)
                        .environment(\.locale, .arabicDigits).font(.wathb(16))
                    FormField(label: "رقم التحويل", text: $reference)
                    FormField(label: "ملاحظة (اختيارية)", text: $note)
                    FieldError(text: error)
                    LoadingButton(title: "حفظ", loading: busy) { save() }
                        .disabled((Shekels.agorot(shekels) ?? 0) <= 0 || reference.isBlank)
                }
                .padding(20)
            }
            .background(Brand.background)
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
            .onAppear { if let suggested, shekels.isEmpty { shekels = Shekels.text(suggested) } }
        }
        .environment(\.layoutDirection, .rightToLeft)
    }

    private func save() {
        guard let agorot = Shekels.agorot(shekels) else { return }
        busy = true
        error = nil
        Task {
            defer { busy = false }
            do {
                try await onSave(MoneyEntryRequest(amount: agorot, onDate: APIDate.string(date), reference: reference.trimmed,
                                                   note: note.isBlank ? nil : note.trimmed))
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}

/// The rest moves to the institution's next «وَثْب يدفع عنكم» programme.
struct CarrySheet: View {
    let programme: ProgrammeInfo
    let amount: Int
    let onSave: (Int, Int) async throws -> Void
    @State private var targets: [ProgrammeInfo]?
    @State private var target = ""
    @State private var shekels = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    if let targets {
                        if targets.isEmpty {
                            Note(text: "لا برنامج قادم لهذه المؤسسة يدفعه وَثْب بعد. أنشئه أولًا، أو سجّل طلب الإبقاء.",
                                 background: Brand.note)
                        } else {
                            MenuField(label: "البرنامج القادم", selection: $target,
                                      options: targets.map { (String($0.id), $0.name) })
                        }
                    } else {
                        WakingLoadingView().frame(minHeight: 80)
                    }
                    ShekelField(label: "المبلغ", text: $shekels)
                    Text("يُحسب في تمويل البرنامج القادم.").font(.wathb(13)).foregroundStyle(Brand.muted)
                    FieldError(text: error)
                    LoadingButton(title: "نقل", loading: busy) { save() }
                        .disabled(Int(target) == nil || (Shekels.agorot(shekels) ?? 0) <= 0)
                }
                .padding(20)
            }
            .background(Brand.background)
            .navigationTitle("نقل إلى البرنامج القادم")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
            .task {
                shekels = Shekels.text(amount)
                let all = (try? await API.programmes()) ?? []
                targets = all.filter { $0.id != programme.id && $0.institution.id == programme.institution.id
                    && $0.wathbPays && $0.stage != "ENDED" && $0.cancelledOn == nil }
            }
        }
        .environment(\.layoutDirection, .rightToLeft)
    }

    private func save() {
        guard let to = Int(target), let agorot = Shekels.agorot(shekels) else { return }
        busy = true
        error = nil
        Task {
            defer { busy = false }
            do { try await onSave(to, agorot); dismiss() } catch { self.error = error.localizedDescription }
        }
    }
}
