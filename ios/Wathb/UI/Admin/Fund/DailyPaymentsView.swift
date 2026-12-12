import SwiftUI

/// «الدفع اليومي»: the fund pays each business its share day by day, once every worker it employed that day under
/// the programme has confirmed receiving the full wage (or was marked absent). The admin pays from Wathb's wallet
/// to the business owner's «محفظة استلام الدعم» and records the transfer reference here.
struct DailyPaymentsView: View {
    var programmeId: Int? = nil
    @State private var groups: [DailyGroup]?
    @State private var error: String?
    @State private var paying: BusinessDayInfo?
    @State private var absent: (BusinessDayInfo, DailyWorker)?
    @State private var toast: String?
    @State private var file: DailyFile?
    @State private var resolving: BusinessDayInfo?
    @State private var downloading = false
    @Environment(\.openURL) private var openURL

    struct DailyFile: Identifiable {
        let url: URL
        var id: URL { url }
    }

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 10) {
                if let groups {
                    if groups.isEmpty {
                        MessageView(message: "لا أيام عمل في أسابيع مفعّلة خلال الأسابيع الثلاثة الأخيرة.")
                    }
                    ForEach(groups) { group in
                        Text(ArabicFormat.date(group.date)).font(.wathb(16, .bold)).padding(.top, 6)
                        ForEach(group.days) { dayCard($0) }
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
        .navigationTitle("الدفع اليومي")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { download() } label: { Label("ملف الدفع", systemImage: "square.and.arrow.down") }
                    .disabled(downloading)
            }
        }
        .sheet(item: $resolving) { d in
            NotesSheet(title: "تم الحل", message: "المنشأة قالت «لم يصلني». اكتب ما اتُّفق عليه بعد الحديث مع الطرفين. الدفعة نفسها لا تتغيّر.",
                       subtitle: "\(d.business.name) · \(ArabicFormat.date(d.date))") { _, notes in
                if let id = d.payment?.id {
                    _ = try await API.resolveDailyPayment(id, notes: notes)
                    toast = "سُجّل الحل"
                    await load()
                }
            }
        }
        .sheet(item: $file) { file in
            VStack(spacing: 16) {
                Text("ملف الأيام الجاهزة للدفع: المحفظة والجهة وعدد العمال المحسوبين والحصة، سطر لكل يوم.")
                    .font(.wathb(15)).multilineTextAlignment(.center)
                ShareLink(item: file.url) { Label("مشاركة الملف", systemImage: "square.and.arrow.up") }
                    .buttonStyle(PrimaryButtonStyle())
            }
            .padding(24)
            .presentationDetents([.height(220)])
            .environment(\.layoutDirection, .rightToLeft)
        }
        .task { await load() }
        .sheet(item: $paying) { day in
            DailyPaySheet(day: day) { message in toast = message; Task { await load() } }
        }
        .alert("تسجيل غياب", isPresented: Binding(get: { absent != nil }, set: { if !$0 { absent = nil } })) {
            Button("غائب", role: .destructive) { if let (_, w) = absent { markAbsent(w) } }
            Button("تراجع", role: .cancel) {}
        } message: {
            Text("على قول المنشأة: «\(absent?.1.name ?? "")» لم يحضر. لا يُحسب ولا يوقف اليوم، ويُبلَّغ ويمكنه الاعتراض.")
        }
        .toast($toast)
    }

    /// The CSV goes to a temporary file to share (it holds wallets: never kept in the app's documents).
    private func download() {
        downloading = true
        Task {
            defer { downloading = false }
            do {
                let data = try await API.dailyReadyFile(programme: programmeId)
                let url = FileManager.default.temporaryDirectory.appendingPathComponent("wathb-fund-daily.csv")
                try data.write(to: url, options: .atomic)
                file = DailyFile(url: url)
            } catch { toast = error.localizedDescription }
        }
    }

    private func color(_ state: String) -> Color {
        switch state {
        case "READY": return Brand.primary
        case "PAID": return Brand.muted
        case "HELD": return Brand.error
        default: return Brand.amber
        }
    }

    private func dayCard(_ d: BusinessDayInfo) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(d.business.name).font(.wathb(16, .medium))
                    Text(d.programme.name).font(.wathb(13)).foregroundStyle(Brand.muted)
                }
                Spacer()
                StatusBadge(text: d.stateDisplay, color: color(d.state))
            }
            if d.state == "READY" {
                DetailRow(label: "المبلغ", value: "\(d.amount.display) (\(d.counted.arabic) × \(d.rate.display))")
                if let wallet = d.wallet {
                    DetailRow(label: "المحفظة", value: "\(ArabicFormat.paymentMethod(wallet.provider)) \(wallet.number)")
                } else {
                    Text("لا محفظة استلام دعم لهذه المنشأة بعد: أضفها من صفحة المنشأة.").font(.wathb(13))
                        .foregroundStyle(Brand.error)
                }
                if let reason = d.blockedReason {
                    Text(reason).font(.wathb(13, .medium)).foregroundStyle(Brand.error)
                }
                Button("تسجيل الدفع") { paying = d }.buttonStyle(PrimaryButtonStyle())
                    .disabled(d.wallet == nil || d.blockedReason != nil)
            } else if let p = d.payment {
                DetailRow(label: "دُفع", value: "\(d.amount.display) · \(p.reference)")
                if let status = p.businessStatus, let label = p.businessStatusDisplay {
                    StatusBadge(text: label, color: SupportPaymentsView.statusColor(status))
                }
                if let resolved = p.adminResolvedAt {
                    Text("تم الحل (\(ArabicFormat.date(resolved))): \(p.adminResolutionNotes ?? "")")
                        .font(.wathb(13)).foregroundStyle(Brand.muted)
                } else if p.canResolve {
                    Button("تم الحل") { resolving = d }.font(.wathb(15, .medium))
                }
            } else if d.state == "HELD" {
                Text("موقوف لشكوى مفتوحة على المنشأة حتى تُحل.").font(.wathb(13)).foregroundStyle(Brand.error)
            }
            ForEach(d.workers) { w in workerRow(d, w) }
        }
        .card()
    }

    @ViewBuilder private func workerRow(_ d: BusinessDayInfo, _ w: DailyWorker) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Image(systemName: w.status == "CONFIRMED" ? "checkmark.circle.fill"
                      : w.status == "ABSENT" ? "minus.circle" : "clock")
                    .foregroundStyle(w.status == "CONFIRMED" ? Brand.primary : Brand.muted)
                Text(w.name.isEmpty ? "عامل" : w.name).font(.wathb(14))
                Spacer()
                Text(w.statusDisplay).font(.wathb(12)).foregroundStyle(Brand.muted)
            }
            if let sms = w.reminderSms {
                Label(sms.display, systemImage: sms.failed ? "exclamationmark.bubble.fill" : "message")
                    .font(.wathb(12, sms.failed ? .medium : .regular))
                    .foregroundStyle(sms.failed ? Brand.error : Brand.muted)
            }
            if let call = w.call, let url = Contact.call(call.phone) {
                Button { openURL(url) } label: {
                    Label("اتصل بالعامل: \(call.name) \(call.phone.localPhone)", systemImage: "phone.fill")
                }
                .font(.wathb(13, .medium))
            }
            if d.payment == nil, ["AWAITING_WORKER", "NOT_DECLARED"].contains(w.status) {
                Button("غائب (على قول المنشأة)") { absent = (d, w) }.font(.wathb(13)).foregroundStyle(Brand.muted)
            }
        }
    }

    private func load() async {
        do { groups = try await API.fundDaily(programme: programmeId); error = nil }
        catch { if groups == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }

    private func markAbsent(_ w: DailyWorker) {
        Task {
            do { _ = try await API.markAbsent(assignment: w.assignmentId); toast = "سُجّل غيابه، وأُبلغ"; await load() }
            catch { toast = error.localizedDescription }
        }
    }
}

struct DailyPaySheet: View {
    let day: BusinessDayInfo
    let onDone: (String) -> Void
    @State private var reference = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: 14) {
                Text("\(day.business.name): \(day.amount.display)").font(.wathb(17, .bold))
                Text("عن يوم \(ArabicFormat.date(day.date))").font(.wathb(14)).foregroundStyle(Brand.muted)
                if let wallet = day.wallet {
                    DetailRow(label: "إلى المحفظة", value: "\(ArabicFormat.paymentMethod(wallet.provider)) \(wallet.number)")
                }
                Text("حوّل المبلغ من محفظة وَثْب ثم سجّل رقم التحويل. تصل المنشأة رسالة بأن حصة الدعم وصلتها.")
                    .font(.wathb(14)).foregroundStyle(Brand.muted)
                FormField(label: "رقم التحويل", text: $reference)
                FieldError(text: error)
                LoadingButton(title: "تسجيل الدفع", loading: busy) { pay() }.disabled(reference.isBlank)
                Spacer()
            }
            .padding(20)
            .navigationTitle("تسجيل الدفع")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.medium, .large])
    }

    private func pay() {
        busy = true
        Task {
            defer { busy = false }
            do {
                let paid = try await API.payBusinessDay(day, reference: reference.trimmed)
                onDone("سُجّل دفع \(paid.amount.display) لـ\(paid.business.name)")
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}
