import SwiftUI

/// «الرصيد المحجوز» (admin): the wages to send from the merchant wallet (manual mode), the businesses' transfers in,
/// the refunds, the weeks and their seats, and the count of every account that holds Wathb money.
struct ReserveHubView: View {
    var body: some View {
        ScrollView {
            VStack(spacing: 10) {
                AdminToolRow(title: "الأجور المستحقة", subtitle: "حوّل الأجر كاملًا للعامل، وسجّل رقم التحويل",
                             icon: "arrow.up.right.circle.fill") { ReservePayoutsView() }
                AdminToolRow(title: "تحويلات المنشآت", subtitle: "سجّل الوارد إلى المحفظة التجارية، وطابق «أعلمنا بتحويلك»",
                             icon: "arrow.down.left.circle.fill") { ReserveTopUpsView() }
                AdminToolRow(title: "الإعادات", subtitle: "إعادة الأرصدة للمنشآت إلى آخر محفظة حوّلت منها",
                             icon: "arrow.uturn.backward.circle.fill") { ReserveRefundsView() }
                AdminToolRow(title: "الأسابيع والمقاعد", subtitle: "حصص المنشآت، والبدائل، ودعم كل أسبوع",
                             icon: "calendar") { ReserveWeeksView() }
                AdminToolRow(title: "مطابقة الحسابات", subtitle: "رصيد كل حساب يحفظ مال وَثْب مقابل ما في التطبيق",
                             icon: "equal.circle.fill") { ReserveCountView() }
            }
            .padding(16)
        }
        .background(Brand.background)
        .navigationTitle("الرصيد المحجوز")
        .navigationBarTitleDisplayMode(.inline)
        .task { await ReserveAdminTexts.load() }  // the fee and deadline sentences of the screens below
    }
}

// MARK: - Payouts

struct ReservePayoutsView: View {
    @State private var sent = false
    @State private var rows: [ReservePayout]?
    @State private var error: String?
    @State private var toast: String?
    @State private var sending: ReservePayout?
    @State private var failing: ReservePayout?
    @State private var deciding: ReservePayout?
    @State private var confirming: (payout: ReservePayout?, action: ServerAction)?
    /// One business's workers paid one after another (PayoutDial): kept while the dialer is open, so the next one is
    /// waiting on return.
    @State private var queue: PayoutQueue?

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 12) {
                Picker("", selection: $sent) {
                    Text("للتحويل").tag(false)
                    Text("حُوِّلت").tag(true)
                }
                .pickerStyle(.segmented)
                if !sent {
                    ForEach(ReserveAdminTexts.batchActions) { action in
                        Button(action.label) { confirming = (nil, action) }.buttonStyle(PrimaryButtonStyle())
                    }
                }
                if let rows {
                    if rows.isEmpty { MessageView(message: sent ? "لا أجور محوَّلة بعد." : "لا أجور بانتظار التحويل.") }
                    ForEach(PayoutDial.groups(rows)) { group in
                        businessHeader(group, rows: rows)
                        ForEach(group.rows) { card($0) }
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
        .refreshable { await load() }
        .task(id: sent) { rows = nil; await load() }
        .navigationTitle("الأجور المستحقة")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
        .alert(confirming?.action.label ?? "", isPresented: Binding(get: { confirming != nil }, set: { if !$0 { confirming = nil } })) {
            Button("تأكيد") { if let c = confirming { runAction(c.payout, c.action) } }
            Button("إلغاء", role: .cancel) {}
        } message: {
            Text(confirming?.action.confirm ?? "")
        }
        .sheet(item: $sending) { p in
            // Sent through Jawwal Pay's transfer code: the number from its message is optional, and no fee is asked.
            let byCode = PayoutDial.dialAction(p) != nil
            ReferenceFeeSheet(title: "سجّل التحويل", subtitle: "\(p.wage.display) إلى \(p.payeeWallet.localPhone) (\(p.payeeProviderName))",
                              feeNote: ReserveAdminTexts.text("payout_fee_note"), byCode: byCode) { reference, fee, _ in
                replace(try await API.reservePayoutSent(p.id, reference: reference, fee: byCode ? 0 : fee,
                                                        via: byCode ? PayoutDial.via : nil))
                toast = "سُجّل التحويل، وأُبلغ العامل"
            }
        }
        .sheet(item: $queue) { q in
            PayoutQueueSheet(queue: q, rows: rows ?? []) { p, reference in
                replace(try await API.reservePayoutSent(p.id, reference: reference, fee: 0, via: PayoutDial.via))
                toast = "سُجّل التحويل، وأُبلغ العامل"
                return PayoutDial.next(q.ids, from: q.ids.firstIndex(of: p.id).map { $0 + 1 } ?? q.ids.count, rows: rows ?? [])
            }
        }
        .sheet(item: $failing) { p in
            NotesSheet(title: "التحويل لم يصل", message: "يبقى التحويل الفاشل في السجل، ويعود الأجر إلى قائمة التحويل برقم جديد.",
                       subtitle: "\(p.worker.name) · \(p.wage.display)") { _, reason in
                _ = try await API.reservePayoutFailed(p.id, reason: reason)
                toast = "عاد الأجر إلى قائمة التحويل"
                await load()
            }
        }
        .sheet(item: $deciding) { p in
            NotesSheet(title: "قرار بعد الاعتراض", message: "يُدفع: يعود إلى قائمة التحويل. لا يُدفع: تعود حصة المنشأة إلى رصيدها، والدعم إلى البرنامج.",
                       subtitle: "\(p.business.name) · \(ArabicFormat.date(p.workDate))",
                       choices: [("pay", "يُدفع"), ("release", "لا يُدفع")]) { choice, note in
                replace(try await API.reservePayoutDecide(p.id, decision: choice, note: note))
                toast = choice == "pay" ? "عاد إلى قائمة التحويل" : "حُرّر المبلغ"
            }
        }
    }

    private func card(_ p: ReservePayout) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top) {
                Text(p.worker.name.isBlank ? "—" : p.worker.name).font(.wathb(16, .medium))
                Spacer()
                StatusBadge(text: p.statusDisplay, color: p.overdue ? Brand.error : (p.status == "QUEUED" ? Brand.primary : Brand.secondary))
            }
            Text("\(p.business.name) · \(ArabicFormat.date(p.workDate)) · \(p.programme.name)").font(.wathb(13)).foregroundStyle(Brand.muted)
            copyRow("الأجر كاملًا", p.wage.display, copy: ReserveFormat.plain(p.wage.amount))
            copyRow("محفظة العامل في \(p.payeeProviderName)", p.payeeWallet.localPhone, copy: p.payeeWallet.localPhone)
            if let action = PayoutDial.dialAction(p) { DialBlock(action: action) { toast = $0 } }
            Text("من رصيد المنشأة \(p.businessShare.display) · من الدعم \(p.supportShare.display)").font(.wathb(12)).foregroundStyle(Brand.muted)
            if p.status == "QUEUED" {
                Text((p.overdue ? "فات موعده: " : "يُحوَّل قبل ") + ReserveFormat.moment(p.dueAt))
                    .font(.wathb(13, p.overdue ? .bold : .regular)).foregroundStyle(p.overdue ? Brand.error : Brand.muted)
            }
            if let line = p.waitingLine { Text(line).font(.wathb(13)).foregroundStyle(Brand.secondary) }
            ForEach(p.transfers, id: \.reference) { t in
                Text("\(t.failed ? "✗" : "✓") \(t.reference) · \(ReserveFormat.moment(t.sentAt))\(t.failed ? " · \(t.failedReason)" : "")")
                    .font(.wathb(12)).foregroundStyle(Brand.muted)
            }
            ForEach(PayoutDial.providerActions(p)) { action in
                Button(action.label) { confirming = (p, action) }.buttonStyle(PrimaryButtonStyle())
            }
            switch p.status {
            case "QUEUED": Button("حوّلت: سجّل الرقم") { sending = p }.buttonStyle(PrimaryButtonStyle())
            case "SENT":
                if p.wageStatus != "VERIFIED_PAID" { Button("التحويل لم يصل") { failing = p }.buttonStyle(OutlineButtonStyle()) }
            case "HELD":
                if p.disputeOpen != true { Button("قرّر") { deciding = p }.buttonStyle(PrimaryButtonStyle()) }
            default: EmptyView()
            }
        }
        .card()
    }

    private func businessHeader(_ group: PayoutDial.Group, rows: [ReservePayout]) -> some View {
        let ids = PayoutDial.queue(group)
        return VStack(alignment: .leading, spacing: 6) {
            Text(group.business.name).font(.wathb(19, .bold))
            Text(PayoutDial.workersLine(group)).font(.wathb(13)).foregroundStyle(Brand.muted)
            if !ids.isEmpty {
                Button(PayoutDial.queueButton(ids.count)) {
                    queue = PayoutQueue(business: group.business.name, ids: ids, start: PayoutDial.next(ids, from: 0, rows: rows))
                }
                .buttonStyle(PrimaryButtonStyle())
            }
        }
        .padding(.top, 8)
    }

    private func copyRow(_ label: String, _ value: String, copy: String) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text(label).font(.wathb(12)).foregroundStyle(Brand.muted)
                Text(value).font(.wathb(17, .medium))
            }
            Spacer()
            Button {
                UIPasteboard.general.string = copy
                toast = "نُسخ: \(copy)"
            } label: { Image(systemName: "doc.on.doc") }
            .accessibilityLabel("نسخ \(label)")
        }
    }

    /// A provider action the server offered (one payout, or all at once): the server's message, then the list again.
    private func runAction(_ payout: ReservePayout?, _ action: ServerAction) {
        Task {
            do {
                let result: ServerActionResult
                if let payout { result = try await API.payoutAction(payout.id, key: action.key) }
                else { result = try await API.payoutBatchAction(key: action.key) }
                toast = result.message
                await load()
            } catch { toast = error.localizedDescription }
        }
    }

    private func replace(_ p: ReservePayout) {
        guard let i = rows?.firstIndex(where: { $0.id == p.id }) else { return }
        rows?[i] = p
    }

    private func load() async {
        do { rows = try await API.reservePayouts(status: sent ? "SENT" : nil); error = nil }
        catch { if rows == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }
}

/// Jawwal Pay's transfer code for one payout: the code (copyable) and the button that opens the dialer with it; on the
/// demo, the code as text and why nothing dials (the server sends no url there).
struct DialBlock: View {
    let action: ServerAction
    var onCopied: (String) -> Void = { _ in }
    @Environment(\.openURL) private var openURL

    var body: some View {
        if let code = action.code {
            let url = PayoutDial.url(action.url)
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text("رمز التحويل").font(.wathb(12)).foregroundStyle(Brand.muted)
                    Text(PayoutDial.ltr(code)).font(.wathb(17, .medium))
                }
                Spacer()
                if url != nil {
                    Button {
                        UIPasteboard.general.string = code
                        onCopied("نُسخ: \(PayoutDial.ltr(code))")
                    } label: { Image(systemName: "doc.on.doc") }
                    .accessibilityLabel("نسخ رمز التحويل")
                }
            }
            if let url {
                Button(action.label) { openURL(url) }.buttonStyle(PrimaryButtonStyle())
            } else if let note = action.note, !note.isEmpty {
                Text(note).font(.wathb(12)).foregroundStyle(Brand.error)
            }
        }
    }
}

/// A business's workers to go through one after another.
struct PayoutQueue: Identifiable, Hashable {
    let business: String
    let ids: [Int]
    let start: Int
    var id: String { "\(business)-\(ids)" }
}

/// One business's workers, one after another: the current one's code, the dialer, then «حُوّل: سجّل والتالي» (the
/// number from Jawwal Pay's message optional) or «تخطَّ». Each transfer is its own USSD call; after the dialer the sheet
/// is still here with the same worker, to record, and then the next.
struct PayoutQueueSheet: View {
    let queue: PayoutQueue
    let rows: [ReservePayout]
    /// Records the transfer; returns where to go next.
    let onMark: (_ payout: ReservePayout, _ reference: String) async throws -> Int
    @State private var at: Int?
    @State private var reference = ""
    @State private var busy = false
    @State private var error: String?
    @State private var toast: String?
    @Environment(\.dismiss) private var dismiss

    private var position: Int { at ?? queue.start }
    private var payout: ReservePayout? {
        guard position < queue.ids.count else { return nil }
        return rows.first { $0.id == queue.ids[position] }
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    if let p = payout, let action = PayoutDial.dialAction(p) {
                        Text(PayoutDial.progress(position, queue.ids.count)).font(.wathb(13)).foregroundStyle(Brand.muted)
                        Text(p.worker.name.isBlank ? "—" : p.worker.name).font(.wathb(18, .bold))
                        Text("\(ArabicFormat.date(p.workDate)) · \(p.wage.display)").font(.wathb(14)).foregroundStyle(Brand.muted)
                        DialBlock(action: action) { toast = $0 }
                        FormField(label: PayoutDial.referenceLabel, text: $reference)
                        Text(PayoutDial.markNote).font(.wathb(12)).foregroundStyle(Brand.muted)
                        FieldError(text: error)
                        LoadingButton(title: "حُوّل: سجّل والتالي", loading: busy) { mark(p) }
                        Button("تخطَّ") { move(to: PayoutDial.next(queue.ids, from: position + 1, rows: rows)) }
                            .buttonStyle(OutlineButtonStyle()).disabled(busy)
                    } else {
                        Text(PayoutDial.queueDone).font(.wathb(16))
                        Button("إغلاق") { dismiss() }.buttonStyle(PrimaryButtonStyle())
                    }
                }
                .padding(20)
            }
            .navigationTitle(queue.business)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إغلاق") { dismiss() } } }
            .toast($toast)
        }
        .environment(\.layoutDirection, .rightToLeft)
        .interactiveDismissDisabled(busy)
    }

    private func move(to next: Int) {
        at = next
        reference = ""
        error = nil
    }

    private func mark(_ p: ReservePayout) {
        busy = true
        Task {
            defer { busy = false }
            do { move(to: try await onMark(p, reference.trimmed)) }
            catch { self.error = error.localizedDescription }
        }
    }
}

/// A transfer number and its fee (and, for a refund, the destination wallet when none is known).
struct ReferenceFeeSheet: View {
    let title: String
    let subtitle: String
    var feeNote = ""
    var feeLabel = "رسوم التحويل (إن وُجدت)"
    var askDestination = false
    /// A payout sent through Jawwal Pay's transfer code: the number optional, no fee field.
    var byCode = false
    let onSave: (_ reference: String, _ fee: Int, _ destination: String?) async throws -> Void
    @State private var reference = ""
    @State private var fee = ""
    @State private var destination = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    Text(subtitle).font(.wathb(15))
                    FormField(label: byCode ? PayoutDial.referenceLabel : "رقم التحويل", text: $reference)
                    if byCode {
                        Text(PayoutDial.markNote).font(.wathb(12)).foregroundStyle(Brand.muted)
                    } else {
                        ShekelField(label: feeLabel, text: $fee)
                        if !feeNote.isEmpty { Text(feeNote).font(.wathb(12)).foregroundStyle(Brand.muted) }
                    }
                    if askDestination { FormField(label: "رقم المحفظة", text: $destination, keyboard: .phonePad) }
                    FieldError(text: error)
                    LoadingButton(title: "حفظ", loading: busy, action: save).disabled(!byCode && reference.isBlank)
                }
                .padding(20)
            }
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.medium, .large])
    }

    private func save() {
        let feeAgorot = fee.isBlank ? 0 : Shekels.agorot(fee)
        guard let feeAgorot else { error = "الرسوم بالشيكل، مثل ٢٫٥"; return }
        busy = true
        Task {
            defer { busy = false }
            do {
                try await onSave(reference.trimmed, feeAgorot, destination.isBlank ? nil : destination.asciiDigitsKeepingPlus)
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}

// MARK: - Top-ups

struct ReserveTopUpsView: View {
    @State private var data: ReserveTopUps?
    @State private var pairs: [(business: NamedRef, programme: NamedRef)] = []
    @State private var error: String?
    @State private var toast: String?
    @State private var recording: TopUpDraft?
    @State private var rejecting: ReserveClaim?
    @State private var voiding: ReserveTopUp?

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 12) {
                if let data {
                    if !data.claims.isEmpty {
                        SectionHeading(title: "«أعلمنا بتحويلك» (\(data.claims.count.arabic))")
                        ForEach(data.claims) { claimCard($0) }
                    }
                    SectionHeading(title: "آخر التحويلات المسجّلة")
                    if data.topups.isEmpty { MessageView(message: "لا تحويلات بعد.") }
                    ForEach(data.topups) { topUpCard($0) }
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
        .navigationTitle("تحويلات المنشآت")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { recording = TopUpDraft() } label: { Label("تسجيل وارد", systemImage: "plus") }
            }
        }
        .toast($toast)
        .sheet(item: $recording) { draft in
            TopUpSheet(draft: draft, pairs: pairs) { r in
                _ = try await API.recordReserveTopUp(r)
                toast = "سُجّل الوارد، وأُبلغت المنشأة"
                await load()
            }
        }
        .sheet(item: $rejecting) { c in
            NotesSheet(title: "رفض الإعلام", message: "لم يصل هذا التحويل إلى المحفظة التجارية.",
                       subtitle: "\(c.business.name) · \(c.amount.display)") { _, note in
                _ = try await API.rejectReserveClaim(c.id, note: note)
                await load()
            }
        }
        .sheet(item: $voiding) { t in
            NotesSheet(title: "إلغاء تحويل مسجّل خطأ", message: "لا يُلغى إن صُرف منه شيء.",
                       subtitle: "\(t.business.name) · \(t.amountCredited.display) · \(t.reference)") { _, reason in
                _ = try await API.voidReserveTopUp(t.id, reason: reason)
                toast = "أُلغي التحويل"
                await load()
            }
        }
    }

    private func claimCard(_ c: ReserveClaim) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(c.business.name).font(.wathb(16, .medium))
            Text("\(c.programme.name) · \(ArabicFormat.date(c.createdAt))").font(.wathb(13)).foregroundStyle(Brand.muted)
            Text("\(c.amount.display) · الرقم \(c.reference) · من \(c.sourceWallet.localPhone)").font(.wathb(14))
            HStack {
                Button("طابِق وسجّل") {
                    recording = TopUpDraft(business: c.business.id, programme: c.programme.id, amount: c.amount.amount,
                                           reference: c.reference, wallet: c.sourceWallet, claim: c.id)
                }
                .buttonStyle(PrimaryButtonStyle())
                Button("لم يصل") { rejecting = c }.buttonStyle(OutlineButtonStyle())
            }
        }
        .card()
    }

    private func topUpCard(_ t: ReserveTopUp) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(t.business.name).font(.wathb(15, .medium))
                Spacer()
                Text(t.amountCredited.display).font(.wathb(15, .bold)).foregroundStyle(t.voided ? Brand.muted : Brand.primary)
                    .strikethrough(t.voided)
            }
            Text("\(t.programme.name) · \(ArabicFormat.date(t.receivedOn)) · \(t.reference)").font(.wathb(13)).foregroundStyle(Brand.muted)
            if t.fee.amount > 0 { Text("أُرسل \(t.amountSent.display)، والرسوم \(t.fee.display)").font(.wathb(12)).foregroundStyle(Brand.muted) }
            if t.voided { Text("ملغى: \(t.voidReason)").font(.wathb(12)).foregroundStyle(Brand.error) }
            else { Button("إلغاء") { voiding = t }.font(.wathb(14)).foregroundStyle(Brand.error) }
        }
        .card()
    }

    private func load() async {
        do {
            data = try await API.reserveTopUps(); error = nil
            var seen = Set<String>()
            pairs = (try await API.reserveWeeks()).flatMap { w in
                w.seats.compactMap { s in s.business.map { (business: $0, programme: w.programme) } }
            }.filter { seen.insert("\($0.business.id)-\($0.programme.id)").inserted }
        } catch { if data == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }
}

struct TopUpDraft: Identifiable {
    let id = UUID()
    var business: Int?
    var programme: Int?
    var amount = 0
    var reference = ""
    var wallet = ""
    var claim: Int?
}

struct TopUpSheet: View {
    let draft: TopUpDraft
    let pairs: [(business: NamedRef, programme: NamedRef)]
    let onSave: (ReserveTopUpRequest) async throws -> Void
    @State private var pair = ""
    @State private var sent = ""
    @State private var fee = ""
    @State private var date = Date()
    @State private var reference = ""
    @State private var wallet = ""
    @State private var provider = "JAWWAL_PAY"
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    private var options: [(String, String)] {
        pairs.map { ("\($0.business.id)-\($0.programme.id)", "\($0.business.name) · \($0.programme.name)") }
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    MenuField(label: "المنشأة والبرنامج", selection: $pair, options: options, disabled: draft.claim != nil)
                    ShekelField(label: "المبلغ المُرسَل", text: $sent)
                    ShekelField(label: "رسوم التحويل (إن وُجدت)", text: $fee)
                    Text(ReserveAdminTexts.text("topup_fee_note")).font(.wathb(12)).foregroundStyle(Brand.muted)
                    DatePicker("تاريخ الوصول", selection: $date, in: ...Date(), displayedComponents: .date)
                        .environment(\.locale, .arabicDigits).font(.wathb(16))
                    FormField(label: "رقم التحويل", text: $reference)
                    FormField(label: "المحفظة التي حُوِّل منها", text: $wallet, keyboard: .phonePad)
                    MenuField(label: "جهتها", selection: $provider,
                              options: [("JAWWAL_PAY", "جوال باي"), ("PALPAY", "بال باي"), ("BANK_OF_PALESTINE", "بنك فلسطين")])
                    FieldError(text: error)
                    LoadingButton(title: "تسجيل", loading: busy, action: save)
                        .disabled(pair.isEmpty || (Shekels.agorot(sent) ?? 0) <= 0 || reference.isBlank || wallet.isBlank)
                }
                .padding(20)
            }
            .navigationTitle("تسجيل وارد")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
            .onAppear {
                if let b = draft.business, let p = draft.programme { pair = "\(b)-\(p)" }
                if draft.amount > 0 { sent = ReserveFormat.plain(draft.amount) }
                reference = draft.reference
                wallet = draft.wallet
            }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.large])
    }

    private func save() {
        let ids = pair.split(separator: "-").compactMap { Int($0) }
        guard ids.count == 2, let amount = Shekels.agorot(sent) else { return }
        guard let feeAgorot = fee.isBlank ? 0 : Shekels.agorot(fee) else { error = "الرسوم بالشيكل، مثل ٢٫٥"; return }
        busy = true
        Task {
            defer { busy = false }
            do {
                try await onSave(ReserveTopUpRequest(business: ids[0], programme: ids[1], amountSent: amount, fee: feeAgorot,
                                                     receivedOn: APIDate.string(date), reference: reference.trimmed,
                                                     sourceWallet: wallet.asciiDigitsKeepingPlus, sourceProvider: provider,
                                                     claim: draft.claim))
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}

// MARK: - Refunds

struct ReserveRefundsView: View {
    @State private var rows: [ReserveRefund]?
    @State private var error: String?
    @State private var toast: String?
    @State private var sending: ReserveRefund?
    @State private var cancelling: ReserveRefund?

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 12) {
                if let rows {
                    if rows.isEmpty { MessageView(message: "لا إعادات مستحقة.") }
                    ForEach(rows) { r in
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                Text(r.business?.name ?? "—").font(.wathb(16, .medium))
                                Spacer()
                                Text(r.amount.display).font(.wathb(16, .bold)).foregroundStyle(Brand.primary)
                            }
                            Text("\(r.programme?.name ?? "") · \(r.reason == "leaving" ? "غادرت البرنامج" : "بطلبها")")
                                .font(.wathb(13)).foregroundStyle(Brand.muted)
                            Text(r.destinationWallet.isEmpty ? "لا محفظة معروفة: اكتبها عند التسجيل."
                                 : "إلى \(r.destinationWallet.localPhone) (\(ArabicFormat.paymentMethod(r.destinationProvider)))")
                                .font(.wathb(14))
                            Text((r.overdue ? "فات موعدها: " : "قبل ") + ReserveFormat.moment(r.dueBy))
                                .font(.wathb(13)).foregroundStyle(r.overdue ? Brand.error : Brand.muted)
                            HStack {
                                Button("أُعيد: سجّل الرقم") { sending = r }.buttonStyle(PrimaryButtonStyle())
                                Button("إلغاء") { cancelling = r }.buttonStyle(OutlineButtonStyle())
                            }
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
        .refreshable { await load() }
        .task { await load() }
        .navigationTitle("الإعادات")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
        .sheet(item: $sending) { r in
            ReferenceFeeSheet(title: "سجّل الإعادة", subtitle: "\(r.amount.display) إلى \(r.business?.name ?? "")",
                              feeNote: ReserveAdminTexts.text("refund_fee_note"), askDestination: r.destinationWallet.isEmpty) { reference, fee, destination in
                _ = try await API.reserveRefundSent(r.id, reference: reference, fee: fee, destination: destination)
                toast = "سُجّلت الإعادة، وأُبلغت المنشأة"
                await load()
            }
        }
        .sheet(item: $cancelling) { r in
            NotesSheet(title: "إلغاء الإعادة", message: "مثلًا: عادت المنشأة إلى البرنامج قبل الإرسال.",
                       subtitle: "\(r.business?.name ?? "") · \(r.amount.display)") { _, reason in
                _ = try await API.reserveRefundCancel(r.id, reason: reason)
                await load()
            }
        }
    }

    private func load() async {
        do { rows = try await API.reserveRefunds(); error = nil }
        catch { if rows == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }
}

// MARK: - Weeks

struct ReserveWeeksView: View {
    @State private var rows: [ReserveWeekRow]?
    @State private var error: String?

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 12) {
                if let rows {
                    if rows.isEmpty { MessageView(message: "لا أسابيع بعد.") }
                    ForEach(rows) { w in
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                Text(w.programme.name).font(.wathb(16, .medium))
                                Spacer()
                                StatusBadge(text: w.statusDisplay, color: w.status == "RUNNING" ? Brand.tertiary : Brand.muted)
                            }
                            Text("\(ArabicFormat.date(w.firstDay)) – \(ArabicFormat.date(w.lastDay)) · \(w.workDays.arabic) أيام عمل")
                                .font(.wathb(13)).foregroundStyle(Brand.muted)
                            Text("موعد التحويل \(ReserveFormat.moment(w.deadline)) · البديل حتى \(ReserveFormat.moment(w.replacementDeadline))")
                                .font(.wathb(12)).foregroundStyle(Brand.muted)
                            Text("الدعم: صُرف \(w.supportUsed.display) من \(w.supportReserved.display)").font(.wathb(13))
                            ForEach(w.seats) { s in
                                Text("• \(s.business?.name ?? "") — \(s.statusDisplay) · الحصة \(s.share.display)\(s.stillToPay > 0 ? " · باقٍ \(s.requested.display)" : "")\(s.replacement ? " · بديلة" : "")")
                                    .font(.wathb(13))
                            }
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
        .refreshable { await load() }
        .task { await load() }
        .navigationTitle("الأسابيع والمقاعد")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func load() async {
        do { rows = try await API.reserveWeeks(); error = nil }
        catch { if rows == nil { self.error = error.localizedDescription } }
    }
}

// MARK: - Count

struct ReserveCountView: View {
    @State private var data: ReserveReconciliation?
    @State private var balances: [Int: String] = [:]
    @State private var note = ""
    @State private var error: String?
    @State private var toast: String?
    @State private var busy = false
    @State private var addingAccount = false
    @State private var funding = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if let data {
                    dueNotes(data.due)
                    SectionHeading(title: "ما يحفظه وَثْب حسب التطبيق")
                    VStack(alignment: .leading, spacing: 6) {
                        ForEach(ReserveReconciliation.parts, id: \.key) { part in
                            if let m = data.holding(part.key), m.amount != 0 || part.key != "fund_fees" {
                                DetailRow(label: part.label, value: m.display)
                            }
                        }
                        if let total = data.holding("total") { DetailRow(label: "المجموع", value: total.display) }
                    }
                    .card()

                    SectionHeading(title: "رصيد كل حساب الآن")
                    if data.accounts.isEmpty { Note(text: "أضف الحسابات التي تحفظ مال وَثْب أولًا.", background: Brand.note) }
                    ForEach(data.accounts) { a in
                        VStack(alignment: .leading, spacing: 4) {
                            ShekelField(label: a.last4.isEmpty ? a.name : "\(a.name) (…\(a.last4))",
                                        text: Binding(get: { balances[a.id] ?? "" }, set: { balances[a.id] = $0 }))
                            if let last = a.lastBalance {
                                Text("آخر عدّ: \(last.display) في \(ReserveFormat.moment(a.lastAsOf))").font(.wathb(12)).foregroundStyle(Brand.muted)
                            }
                        }
                    }
                    if !data.accounts.isEmpty {
                        FormField(label: "ملاحظة (اختيارية)", text: $note)
                        FieldError(text: error)
                        LoadingButton(title: "حفظ العدّ", loading: busy, action: save)
                            .disabled(data.accounts.contains { Shekels.agorot(balances[$0.id] ?? "") == nil })
                    }
                    HStack {
                        Button("حساب جديد") { addingAccount = true }.buttonStyle(OutlineButtonStyle())
                        Button("تمويل تشغيلي") { funding = true }.buttonStyle(OutlineButtonStyle())
                    }

                    if !data.counts.isEmpty {
                        SectionHeading(title: "آخر العدّات")
                        ForEach(data.counts) { c in
                            VStack(alignment: .leading, spacing: 4) {
                                HStack {
                                    Text(ReserveFormat.moment(c.asOf)).font(.wathb(14, .medium))
                                    Spacer()
                                    StatusBadge(text: c.matches ? "متطابق" : "فرق \(c.difference.display)",
                                                color: c.matches ? Brand.tertiary : Brand.error)
                                }
                                Text("الحسابات \(c.snapshotTotal.display) · التطبيق \(c.appTotal.display)").font(.wathb(13)).foregroundStyle(Brand.muted)
                            }
                            .card()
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
        .background(Brand.background)
        .refreshable { await load() }
        .task { await load() }
        .navigationTitle("مطابقة الحسابات")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
        .sheet(isPresented: $addingAccount) {
            NotesSheet(title: "حساب جديد", message: "اكتب اسم الحساب كما يظهر في كشفه (دون رقمه كاملًا).",
                       choices: [("MERCHANT_WALLET", "محفظة تجارية"), ("BANK", "بنك"), ("OTHER", "آخر")]) { kind, name in
                _ = try await API.addMoneyAccount(name: name, kind: kind, last4: "")
                await load()
            }
        }
        .sheet(isPresented: $funding) {
            ReferenceFeeSheet(title: "تمويل تشغيلي", subtitle: "مال وَثْب الذي يغطي رسوم التحويلات.",
                              feeLabel: "المبلغ") { reference, amount, _ in
                guard amount > 0 else { throw OperatingAmountError() }
                _ = try await API.recordOperating(kind: "FUNDING", amount: amount, reference: reference, note: "")
                toast = "سُجّل التمويل"
                await load()
            }
        }
    }

    @ViewBuilder private func dueNotes(_ due: ReserveReconciliation.Due) -> some View {
        let late = due.reconcileWeeks.filter(\.overdue)
        if !late.isEmpty {
            Note(text: "فات موعد المطابقة بعد إغلاق \(late.count.arabic) أسبوع. احفظ عدًّا جديدًا.", background: Brand.errorContainer)
        } else if !due.reconcileWeeks.isEmpty {
            Note(text: "أُغلق \(due.reconcileWeeks.count.arabic) أسبوع منذ آخر عدّ. \(ReserveAdminTexts.text("reconcile_note"))", background: Brand.note)
        }
        if due.payoutsOverdue > 0 { Note(text: "\(due.payoutsOverdue.arabic) أجر فات موعد تحويله.", background: Brand.errorContainer) }
        if due.payoutsShort > 0 { Note(text: "\(due.payoutsShort.arabic) أجر لا يكفيه الرصيد.", background: Brand.note) }
        if due.refundsOverdue > 0 { Note(text: "\(due.refundsOverdue.arabic) إعادة فات موعدها.", background: Brand.errorContainer) }
    }

    private func save() {
        guard let data else { return }
        let rows = data.accounts.compactMap { a in Shekels.agorot(balances[a.id] ?? "").map { AccountBalance(account: a.id, balance: $0) } }
        busy = true
        Task {
            defer { busy = false }
            do {
                let count = try await API.recordReserveCount(rows, note: note.trimmed)
                toast = count.matches ? "حُفظ العدّ: متطابق" : "حُفظ العدّ: فرق \(count.difference.display)"
                balances = [:]; note = ""; error = nil
                await load()
            } catch { self.error = error.localizedDescription }
        }
    }

    private func load() async {
        do { data = try await API.reserveReconciliation(); error = nil }
        catch { if data == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }
}

struct OperatingAmountError: LocalizedError {
    var errorDescription: String? { "اكتب مبلغ التمويل." }
}
