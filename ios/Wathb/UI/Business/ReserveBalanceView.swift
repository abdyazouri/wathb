import SwiftUI

/// «الرصيد المحجوز»: in the weeks of a programme where Wathb pays the workers' wages, the business transfers its
/// share of the week's wages to Wathb's merchant wallet before the deadline; Wathb pays each worker the full wage from
/// it and adds the programme's support. What is left is netted in the next week's request, or goes back to the wallet
/// the business paid from.
struct ReserveBalanceView: View {
    @State private var summary: ReserveSummary?
    @State private var error: String?
    @State private var toast: String?
    @State private var notifying: ReserveAccount?
    @State private var refunding: ReserveAccount?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if let summary {
                    if summary.accounts.isEmpty {
                        MessageView(message: summary.text("empty"))
                    }
                    if !summary.accounts.isEmpty, !summary.text("intro").isEmpty {
                        Note(text: summary.text("intro"), background: Brand.note)
                    }
                    ForEach(summary.accounts) { account(summary, $0) }
                } else if let error {
                    MessageView(message: error, isError: true) { Task { await load() } }
                } else {
                    LoadingView().frame(height: 300)
                }
            }
            .padding(16)
        }
        .background(Brand.background)
        .refreshable { await load() }
        .task { await load() }
        .navigationTitle("الرصيد المحجوز")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
        .sheet(item: $notifying) { account in
            TransferNoticeSheet(account: account, suggested: account.openSeat?.stillToPay ?? 0,
                                walletNote: summary?.text("notice_wallet_note") ?? "") { notice in
                _ = try await API.notifyReserveTransfer(notice)
                toast = summary?.text("notice_sent")
            }
        }
        .alert("إعادة الرصيد", isPresented: Binding(get: { refunding != nil }, set: { if !$0 { refunding = nil } }),
               presenting: refunding) { account in
            Button("نعم، أعيدوه") { refund(account) }
            Button("إلغاء", role: .cancel) {}
        } message: { account in
            Text(account.refundConfirm)
        }
    }

    private func account(_ summary: ReserveSummary, _ a: ReserveAccount) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            SectionHeading(title: a.programme.name)
            VStack(alignment: .leading, spacing: 6) {
                DetailRow(label: "متاح", value: a.free.display)
                DetailRow(label: "محجوز لأسبوع جارٍ", value: a.committed.display)
                if a.held.amount > 0 { DetailRow(label: "معلّق لأجور لم تُحوَّل بعد", value: a.held.display) }
                DetailRow(label: "المجموع", value: a.total.display)
            }
            .card()

            if let seat = a.openSeat { request(summary, a, seat) }
            ForEach(a.seats.filter { $0.status != "INVITED" }) { seatRow($0) }

            if let refund = a.dueRefund {
                Note(text: "إعادة \(refund.amount.display) إلى المحفظة \(refund.destinationWallet.localPhone) قبل \(ReserveFormat.moment(refund.dueBy)).",
                     background: Brand.note)
            } else if a.free.amount > 0, a.openSeat == nil {
                Button("أعيدوا رصيدي المتاح") { refunding = a }.buttonStyle(OutlineButtonStyle())
            }

            if !a.entries.isEmpty {
                Text("آخر الحركات").font(.wathb(15, .bold)).padding(.top, 4)
                ForEach(a.entries) { e in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(e.kindDisplay).font(.wathb(14, .medium))
                            Text(ArabicFormat.date(e.at)).font(.wathb(12)).foregroundStyle(Brand.muted)
                        }
                        Spacer()
                        Text(e.amount.display).font(.wathb(14))
                    }
                    .card()
                }
            }
        }
    }

    /// The open request: what to transfer, to which wallet, by when.
    private func request(_ summary: ReserveSummary, _ a: ReserveAccount, _ seat: ReserveSeat) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("مطلوب لأسبوع \(ArabicFormat.date(seat.firstDay)) – \(ArabicFormat.date(seat.lastDay))")
                .font(.wathb(16, .bold))
            DetailRow(label: "حصتكم من أجور الأسبوع", value: seat.share.display)
            DetailRow(label: "المتاح في رصيدكم يُخصم منها", value: a.free.display)
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text("حوّلوا").font(.wathb(13)).foregroundStyle(Brand.muted)
                    Text(seat.requested.display).font(.wathb(22, .bold)).foregroundStyle(Brand.primary)
                }
                Spacer()
                copyButton(ReserveFormat.plain(seat.requested.amount), label: "المبلغ")
            }
            if !summary.merchant.wallet.isEmpty {
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("إلى محفظة وَثْب في \(ArabicFormat.paymentMethod(summary.merchant.provider))")
                            .font(.wathb(13)).foregroundStyle(Brand.muted)
                        Text(summary.merchant.wallet.localPhone).font(.wathb(17))
                    }
                    Spacer()
                    copyButton(summary.merchant.wallet.localPhone, label: "رقم المحفظة")
                }
            }
            Text("قبل \(ReserveFormat.moment(seat.deadline)). \(summary.text("request_note"))")
                .font(.wathb(13)).foregroundStyle(Brand.muted)
            if let card = a.collect { ServerCardView(card: card) { await load() } }
            Button("حوّلت: أعلمني وَثْب") { notifying = a }.buttonStyle(PrimaryButtonStyle())
        }
        .card()
    }

    private func seatRow(_ seat: ReserveSeat) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text("أسبوع \(ArabicFormat.date(seat.firstDay))").font(.wathb(15, .medium))
                Spacer()
                StatusBadge(text: seat.statusDisplay, color: seat.status == "FUNDED" ? Brand.tertiary : Brand.muted)
            }
            Text("الحصة \(seat.share.display) · صُرف منها \(seat.used.display) · حتى \(seat.capacity.arabic) عمال يوميًا")
                .font(.wathb(13)).foregroundStyle(Brand.muted)
            if seat.replacement { Text("بديلًا عن منشأة أخرى، لهذا الأسبوع فقط.").font(.wathb(12)).foregroundStyle(Brand.muted) }
        }
        .card()
    }

    private func copyButton(_ value: String, label: String) -> some View {
        Button {
            UIPasteboard.general.string = value
            toast = "نُسخ: \(value)"
        } label: { Image(systemName: "doc.on.doc") }
        .accessibilityLabel("نسخ \(label)")
    }

    private func load() async {
        do { summary = try await API.reserve(); error = nil }
        catch { if summary == nil { self.error = error.localizedDescription } }
    }

    private func refund(_ a: ReserveAccount) {
        Task {
            do {
                _ = try await API.requestReserveRefund(programme: a.programme.id)
                toast = "سجّلنا طلب الإعادة."
                await load()
            } catch { toast = error.localizedDescription }
        }
    }
}

/// «أعلمنا بتحويلك»: the amount, the transfer number and the wallet it came from. It adds nothing by itself: the admin
/// matches it with the merchant wallet's statement.
struct TransferNoticeSheet: View {
    let account: ReserveAccount
    let suggested: Int
    var walletNote = ""
    let onSend: (ReserveTransferNotice) async throws -> Void
    @State private var shekels = ""
    @State private var reference = ""
    @State private var wallet = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    ShekelField(label: "المبلغ المحوَّل", text: $shekels)
                    FormField(label: "رقم العملية", text: $reference)
                    FormField(label: "المحفظة التي حوّلتم منها", text: $wallet, keyboard: .phonePad)
                    if !walletNote.isEmpty { Text(walletNote).font(.wathb(12)).foregroundStyle(Brand.muted) }
                    FieldError(text: error)
                    LoadingButton(title: "إرسال", loading: busy, action: send)
                        .disabled((Shekels.agorot(shekels) ?? 0) <= 0 || reference.isBlank || wallet.isBlank)
                }
                .padding(20)
            }
            .navigationTitle("أعلمنا بتحويلك")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
            .onAppear { if shekels.isEmpty, suggested > 0 { shekels = ReserveFormat.plain(suggested) } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.medium, .large])
    }

    private func send() {
        guard let amount = Shekels.agorot(shekels) else { return }
        busy = true
        Task {
            defer { busy = false }
            do {
                try await onSend(ReserveTransferNotice(programme: account.programme.id, amount: amount,
                                                       reference: reference.trimmed,
                                                       sourceWallet: wallet.asciiDigitsKeepingPlus))
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}
