import SwiftUI

// MARK: - «دفعات الدعم»

/// «ملف المنشأة ← دفعات الدعم»: the weekly payments institutions recorded for this business.
/// A pending one is confirmed («تأكيد الاستلام») or reported as not received («لم أستلمها»).
struct SupportPaymentsView: View {
    @State private var payments: [SupportPayment]?
    @State private var error: String?
    @State private var busy: String?
    @State private var toast: String?
    @State private var confirmNotReceived: SupportPayment?

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 10) {
                if let payments {
                    if payments.isEmpty { MessageView(message: "لا توجد دفعات دعم بعد.") }
                    ForEach(payments) { row($0) }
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
        do { payments = try await API.supportPayments(); error = nil }
        catch { if payments == nil { self.error = error.localizedDescription } }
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
