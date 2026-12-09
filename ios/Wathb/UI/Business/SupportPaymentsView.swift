import SwiftUI

// MARK: - «دفعات الدعم»

/// One row of «دفعات الدعم»: an institution's weekly payment, or a day of the Wathb fund's daily support.
enum SupportItem: Identifiable, Hashable {
    case weekly(SupportPayment)
    case daily(DailySupportDay)

    var id: String {
        switch self {
        case .weekly(let p): return "w-\(p.id)"
        case .daily(let d): return "d-\(d.id)"
        }
    }

    /// Newest first: when the weekly payment was recorded, when the day was paid (or its date while unpaid).
    var sortKey: String {
        switch self {
        case .weekly(let p): return p.recordedAt ?? p.weekEnd
        case .daily(let d): return d.paidAt ?? d.date
        }
    }

    static func merged(weekly: [SupportPayment], daily: [DailySupportDay]) -> [SupportItem] {
        (weekly.map(SupportItem.weekly) + daily.map(SupportItem.daily)).sorted { $0.sortKey > $1.sortKey }
    }
}

/// «ملف المنشأة ← دفعات الدعم»: the weekly payments institutions recorded for this business, and the Wathb fund's
/// daily support. A pending one is confirmed («تأكيد الاستلام») or reported as not received («لم أستلمها»).
struct SupportPaymentsView: View {
    @State private var payments: [SupportPayment]?
    @State private var days: [DailySupportDay] = []
    @State private var error: String?
    @State private var busy: String?
    @State private var toast: String?
    @State private var confirmNotReceived: SupportPayment?
    @State private var dayNotReceived: DailySupportDay?

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 10) {
                if let payments {
                    let items = SupportItem.merged(weekly: payments, daily: days)
                    if items.isEmpty { MessageView(message: "لا توجد دفعات دعم بعد.") }
                    ForEach(items) { item in
                        switch item {
                        case .weekly(let p): row(p)
                        case .daily(let d): dayRow(d)
                        }
                    }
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
        .navigationTitle("دفعات الدعم")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
        .alert("لم أستلمها",
               isPresented: Binding(get: { confirmNotReceived != nil }, set: { if !$0 { confirmNotReceived = nil } }),
               presenting: confirmNotReceived) { payment in
            Button("لم أستلمها", role: .destructive) { respond(payment, received: false) }
            Button("تراجع", role: .cancel) {}
        } message: { _ in
            Text("هل أنت متأكد أنك لم تستلم هذه الدفعة؟ سيتواصل فريق وَثْب معك ومع المؤسسة.")
        }
        .alert("لم يصلني",
               isPresented: Binding(get: { dayNotReceived != nil }, set: { if !$0 { dayNotReceived = nil } }),
               presenting: dayNotReceived) { day in
            Button("لم يصلني", role: .destructive) { respond(day, received: false) }
            Button("تراجع", role: .cancel) {}
        } message: { _ in
            Text("هل أنت متأكد أن حصة هذا اليوم لم تصلك؟ سيراجع فريق وَثْب التحويل ويتواصل معك.")
        }
    }

    static func dayColor(_ d: DailySupportDay) -> Color {
        if let status = d.status { return statusColor(status) }
        switch d.state {
        case "HELD": return Brand.error
        case "READY": return Brand.primary
        default: return Brand.amber
        }
    }

    private func dayRow(_ d: DailySupportDay) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top) {
                Text("دعم يومي من صندوق وَثْب").font(.wathb(16, .bold))
                Spacer(minLength: 8)
                StatusBadge(text: d.statusDisplay ?? d.stateDisplay, color: Self.dayColor(d))
            }
            Text("\(d.programme.name) · \(ArabicFormat.date(d.date))").font(.wathb(13)).foregroundStyle(Brand.muted)
            Text(d.amountDisplay.arabicAmount).font(.wathb(20, .bold)).foregroundStyle(Brand.primary)
            Text(d.workers == 1 ? "عامل واحد" : "\(d.workers.arabic) عمال").font(.wathb(13)).foregroundStyle(Brand.muted)
            if d.status != nil {
                Text(d.stateDisplay + (d.paidAt.map { " · \(ArabicFormat.date($0))" } ?? ""))
                    .font(.wathb(13)).foregroundStyle(Brand.muted)
            }
            if let reference = d.reference {
                Text("رقم التحويل: \(reference)").font(.wathb(13)).foregroundStyle(Brand.muted)
                    .environment(\.layoutDirection, .rightToLeft)
            }
            if d.canRespond {
                HStack(spacing: 10) {
                    Button("تأكيد الاستلام") { respond(d, received: true) }
                        .buttonStyle(PrimaryButtonStyle())
                    Button("لم يصلني") { dayNotReceived = d }
                        .buttonStyle(OutlineButtonStyle(color: Brand.error))
                }
                .disabled(busy != nil)
                .padding(.top, 4)
            }
        }
        .card()
    }

    private func respond(_ d: DailySupportDay, received: Bool) {
        guard let paymentId = d.paymentId else { return }
        busy = d.id
        Task {
            defer { busy = nil }
            do {
                let updated = received
                    ? try await API.confirmDailySupport(paymentId)
                    : try await API.dailySupportNotReceived(paymentId)
                if let i = days.firstIndex(where: { $0.id == updated.id }) { days[i] = updated }
                toast = received ? "تم تأكيد الاستلام" : "أبلغنا فريق وَثْب"
            } catch {
                toast = error.localizedDescription
                await load()
            }
        }
    }

    static func weekLine(_ p: SupportPayment) -> String {
        "الأسبوع \(p.weekNumber.arabic) · \(ArabicFormat.date(p.weekStart)) – \(ArabicFormat.date(p.weekEnd))"
    }

    static func statusColor(_ status: String) -> Color {
        switch status {
        case "CONFIRMED": return Brand.primary
        case "NOT_RECEIVED": return Brand.error
        default: return Brand.secondary
        }
    }

    private func row(_ p: SupportPayment) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top) {
                Text(p.institution).font(.wathb(16, .bold))
                Spacer(minLength: 8)
                StatusBadge(text: p.statusDisplay, color: Self.statusColor(p.status))
            }
            Text(Self.weekLine(p)).font(.wathb(13)).foregroundStyle(Brand.muted)
            Text(p.amountDisplay.arabicAmount).font(.wathb(20, .bold)).foregroundStyle(Brand.primary)
            if let reference = p.reference, !reference.isBlank {
                Text("رقم المرجع: \(reference)").font(.wathb(13)).foregroundStyle(Brand.muted)
            }
            if p.status == "PENDING" {
                HStack(spacing: 10) {
                    Button("تأكيد الاستلام") { respond(p, received: true) }
                        .buttonStyle(PrimaryButtonStyle())
                    Button("لم أستلمها") { confirmNotReceived = p }
                        .buttonStyle(OutlineButtonStyle(color: Brand.error))
                }
                .disabled(busy != nil)
                .padding(.top, 4)
            }
        }
        .card()
    }

    private func load() async {
        // The daily support is optional: an older server has no such list, and the weekly one still shows.
        async let daily = try? await API.dailySupport()
        do { payments = try await API.supportPayments(); error = nil }
        catch { if payments == nil { self.error = error.localizedDescription } }
        days = await daily ?? days
    }

    private func respond(_ p: SupportPayment, received: Bool) {
        busy = p.id
        Task {
            defer { busy = nil }
            do {
                let updated = received
                    ? try await API.confirmSupportPayment(p.id)
                    : try await API.supportPaymentNotReceived(p.id)
                if let i = payments?.firstIndex(where: { $0.id == updated.id }) { payments?[i] = updated }
                toast = received ? "تم تأكيد الاستلام" : "أبلغنا فريق وَثْب"
            } catch {
                // e.g. 409 «سبق أن رددت على هذه الدفعة.»: show it and take the server's state.
                toast = error.localizedDescription
                await load()
            }
        }
    }
}
