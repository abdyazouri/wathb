import SwiftUI

/// «الرسائل النصية»: SMS through HotSMS. The credits, the delivery-report webhook («ربط الويب هوك»), a test SMS to
/// the admin's own phone, a preview that sends nothing, and the last 50 messages.
struct SmsView: View {
    @State private var summary: SmsSummary?
    @State private var messages: [SmsMessageInfo]?
    @State private var error: String?
    @State private var busy: String?
    @State private var confirmTest = false
    @State private var confirmConnect = false
    @State private var previewing = false
    @State private var result: (text: String, ok: Bool)?
    @State private var resending: SmsMessageInfo?
    @State private var toast: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if let summary {
                    if !summary.enabled { Note(text: summary.problem, background: Brand.note) }
                    creditsCard(summary)
                    webhookCard(summary)
                    actionsCard(summary)
                    countsCard(summary)
                    messagesSection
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
        .navigationTitle("الرسائل النصية")
        .navigationBarTitleDisplayMode(.inline)
        .task { await load() }
        .sheet(isPresented: $previewing) { SmsPreviewSheet() }
        .alert("رسالة تجريبية لرقمك؟", isPresented: $confirmTest) {
            Button("إرسال") { sendTest() }
            Button("تراجع", role: .cancel) {}
        } message: {
            Text("تصل رسالة قصيرة ثابتة إلى رقمك المسجّل في وَثْب، وتُحسب من رصيد HotSMS.")
        }
        .toast($toast)
        .alert(resending?.state == "UNKNOWN" ? "قد تصل الرسالة مرتين" : "إعادة الإرسال؟",
               isPresented: Binding(get: { resending != nil }, set: { if !$0 { resending = nil } }),
               presenting: resending) { m in
            Button(m.state == "UNKNOWN" ? "أعد الإرسال رغم ذلك" : "إعادة الإرسال") { resend(m) }
            Button("تراجع", role: .cancel) {}
        } message: { m in
            Text(m.state == "UNKNOWN"
                 ? "لا نعرف إن وصلت هذه الرسالة: ربما وصلت. إن أعدت إرسالها قد تصل مرتين، وتُحسب من الرصيد."
                 : "تُرسل رسالة جديدة بالنص نفسه إلى الرقم نفسه، وتُحسب من الرصيد.")
        }
        .alert("ربط الويب هوك؟", isPresented: $confirmConnect) {
            Button("ربط") { connect() }
            Button("تراجع", role: .cancel) {}
        } message: {
            Text("يحفظ الخادم عنوان تقارير التسليم عند HotSMS ويطلب تقريرًا تجريبيًا. لا يمر المفتاح بالتطبيق.")
        }
    }

    // MARK: Cards

    private func creditsCard(_ s: SmsSummary) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("الرصيد").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
            if s.configured {
                Text(s.account.credits.isEmpty ? "—" : s.account.credits.arabicDigits)
                    .font(.wathb(28, .bold))
                    .foregroundStyle(s.account.creditsLow ? Brand.error : .primary)
                if s.account.creditsLow {
                    Text("أقل من \(s.lowCreditThreshold.arabic): اشحن الرصيد من بوابة HotSMS.")
                        .font(.wathb(13)).foregroundStyle(Brand.error)
                }
            } else {
                Text("HOTSMS_API_TOKEN غير مضبوط.").font(.wathb(14)).foregroundStyle(Brand.muted)
            }
            if !s.account.error.isEmpty { Note(text: s.account.error, background: Brand.errorContainer) }
            Text("المرسل: \(s.sender)").font(.wathb(12)).foregroundStyle(Brand.muted)
            Text(s.wageReminders ? "تذكيرات الأجور بالرسائل النصية: تعمل" : "تذكيرات الأجور بالرسائل النصية: متوقفة")
                .font(.wathb(12)).foregroundStyle(Brand.muted)
            if let c = s.phoneCodes {
                let full = c.last24h >= c.dailyCap || c.lastHour >= c.hourlyCap
                Text("رموز التحقق آخر ٢٤ ساعة: \(c.last24h.arabic) من \(c.dailyCap.arabic)، وآخر ساعة: \(c.lastHour.arabic) من \(c.hourlyCap.arabic)")
                    .font(.wathb(12, full ? .medium : .regular))
                    .foregroundStyle(full ? Brand.error : Brand.muted)
            }
        }
        .card()
    }

    private func webhookCard(_ s: SmsSummary) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("تقارير التسليم (الويب هوك)").font(.wathb(15, .medium))
                Spacer()
                StatusBadge(text: s.account.webhookDisplay, color: SmsLabels.webhookColor(s.account.webhookState))
            }
            if s.account.webhookState != "active" {
                Text("بلا ويب هوك يعمل لا نعرف إن وصلت الرسائل.").font(.wathb(13)).foregroundStyle(Brand.muted)
            }
            LoadingButton(title: "ربط الويب هوك", loading: busy == "connect") { confirmConnect = true }
                .disabled(!s.canConnectWebhook || busy != nil)
            if !s.canConnectWebhook {
                Text("يحتاج HOTSMS_API_TOKEN وHOTSMS_DLR_KEY وPUBLIC_BASE_URL بـ https على الخادم.")
                    .font(.wathb(12)).foregroundStyle(Brand.muted)
            }
        }
        .card()
    }

    private func actionsCard(_ s: SmsSummary) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            LoadingButton(title: "رسالة تجريبية لرقمي", loading: busy == "test") { confirmTest = true }
                .disabled(!s.enabled || busy != nil)
            Button { previewing = true } label: {
                Label("معاينة بدون إرسال", systemImage: "eye").frame(maxWidth: .infinity)
            }
            .font(.wathb(15, .medium))
            .padding(.vertical, 10)
            .disabled(!s.configured)
            if let result {
                Note(text: result.text, background: result.ok ? Brand.successContainer : Brand.errorContainer)
            }
        }
        .card()
    }

    private func countsCard(_ s: SmsSummary) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("آخر ٧ أيام").font(.wathb(15, .medium))
            countRow(s.last7Days.states.filter { $0.count > 0 }) { SmsLabels.stateColor($0.state ?? "") }
            countRow(s.last7Days.deliveries.filter { $0.count > 0 }) { SmsLabels.deliveryColor($0.status ?? "") }
            if s.last7Days.states.allSatisfy({ $0.count == 0 }) {
                Text("لا رسائل.").font(.wathb(13)).foregroundStyle(Brand.muted)
            }
        }
        .card()
    }

    private func countRow(_ items: [SmsSummary.Count], color: @escaping (SmsSummary.Count) -> Color) -> some View {
        FlowRow(items: items) { c in StatusBadge(text: "\(c.display): \(c.count.arabic)", color: color(c)) }
    }

    @ViewBuilder private var messagesSection: some View {
        Text("آخر الرسائل").font(.wathb(17, .bold)).padding(.top, 4)
        if let messages {
            if messages.isEmpty { Text("لا رسائل بعد.").font(.wathb(14)).foregroundStyle(Brand.muted) }
            ForEach(messages) { m in messageRow(m) }
        } else {
            ProgressView().frame(maxWidth: .infinity).padding()
        }
    }

    private func messageRow(_ m: SmsMessageInfo) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top) {
                Text(m.purposeDisplay).font(.wathb(15, .medium))
                Spacer()
                StatusBadge(text: m.stateDisplay, color: SmsLabels.stateColor(m.state))
            }
            HStack {
                Text(m.phone.localPhone).font(.wathb(13)).foregroundStyle(Brand.muted)
                    .environment(\.layoutDirection, .leftToRight)
                Spacer()
                if !m.deliveryStatus.isEmpty {
                    StatusBadge(text: m.deliveryDisplay, color: SmsLabels.deliveryColor(m.deliveryStatus))
                } else if m.state == "SENT" {
                    Text("لا تقرير تسليم بعد").font(.wathb(12)).foregroundStyle(Brand.muted)
                }
            }
            if !m.lastError.isEmpty {
                Note(text: m.lastError, background: m.state == "UNKNOWN" ? Brand.note : Brand.errorContainer)
            }
            if m.resendOf != nil {
                Label("إعادة إرسال", systemImage: "arrow.uturn.left").font(.wathb(12)).foregroundStyle(Brand.muted)
            }
            if m.canResend == true {
                Button { resending = m } label: { Label("إعادة الإرسال", systemImage: "arrow.clockwise") }
                    .font(.wathb(14, .medium)).foregroundStyle(Brand.primary)
                    .disabled(busy != nil)
            }
            Text(ArabicFormat.date(m.createdAt)).font(.wathb(12)).foregroundStyle(Brand.muted)
        }
        .card()
    }

    // MARK: Actions

    private func load() async {
        do {
            summary = try await API.smsSummary()
            error = nil
        } catch { if summary == nil { self.error = error.localizedDescription } }
        messages = (try? await API.smsMessages()) ?? messages ?? []
    }

    private func sendTest() {
        busy = "test"; result = nil
        Task {
            defer { busy = nil }
            do {
                let r = try await API.sendTestSms()
                result = (r.message, r.ok)
            } catch { result = (error.localizedDescription, false) }
            await load()
        }
    }

    private func resend(_ m: SmsMessageInfo) {
        busy = "resend"
        Task {
            defer { busy = nil }
            do {
                let new = try await API.resendSms(m.id, confirmUnknown: m.state == "UNKNOWN")
                toast = new.state == "SENT" ? "أُعيد الإرسال" : (new.lastError.isEmpty ? new.stateDisplay : new.lastError)
            } catch { toast = error.localizedDescription }
            await load()
        }
    }

    private func connect() {
        busy = "connect"; result = nil
        Task {
            defer { busy = nil }
            do {
                let r = try await API.connectSmsWebhook()
                result = (r.message, r.testOk)
            } catch { result = (error.localizedDescription, false) }
            await load()
        }
    }
}

/// «معاينة بدون إرسال»: HotSMS's routing, segments and cost for a text to the admin's own number. Nothing is sent.
struct SmsPreviewSheet: View {
    @State private var text = ""
    @State private var busy = false
    @State private var preview: SmsPreview?
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Text("تسأل HotSMS عن عدد الأجزاء والتكلفة دون إرسال. الرسالة العربية الواحدة ٧٠ حرفًا.")
                        .font(.wathb(14)).foregroundStyle(Brand.muted)
                    HStack {
                        Text("النص").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
                        Spacer()
                        Text("\(smsLength.arabic) حرفًا").font(.wathb(12))
                            .foregroundStyle(smsLength > 70 ? Brand.error : Brand.muted)
                    }
                    TextEditor(text: $text)
                        .font(.wathb(16))
                        .scrollContentBackground(.hidden)
                        .frame(minHeight: 110)
                        .padding(8)
                        .background(Brand.field, in: RoundedRectangle(cornerRadius: 12))
                    FieldError(text: error)
                    LoadingButton(title: "معاينة", loading: busy) { run() }.disabled(text.isBlank)
                    if let preview {
                        VStack(alignment: .leading, spacing: 8) {
                            DetailRow(label: "الأحرف", value: preview.characters.arabic)
                            DetailRow(label: "الأجزاء", value: preview.segments?.text ?? "—")
                            DetailRow(label: "التكلفة", value: preview.cost?.text ?? "—")
                            DetailRow(label: "يمكن الإرسال", value: preview.canSend?.text ?? "—")
                        }
                        .card()
                    }
                }
                .padding(20)
            }
            .background(Brand.background)
            .navigationTitle("معاينة بدون إرسال")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إغلاق") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .presentationDetents([.large])
    }

    /// As the SMS counts it: every mark (fatha, shadda, sukun) is a character.
    private var smsLength: Int { text.utf16.count }

    private func run() {
        busy = true; error = nil; preview = nil
        Task {
            defer { busy = false }
            do { preview = try await API.previewSms(text: text.trimmed) }
            catch { self.error = error.localizedDescription }
        }
    }
}

enum SmsLabels {
    static func stateColor(_ s: String) -> Color {
        switch s {
        case "SENT": return Brand.primary
        case "FAILED", "FILTERED": return Brand.error
        case "UNKNOWN": return Brand.amber
        default: return Brand.muted
        }
    }

    static func deliveryColor(_ s: String) -> Color {
        switch s {
        case "DELIVERED": return Brand.primary
        case "UNDELIVERED", "EXPIRED", "REJECTED": return Brand.error
        default: return Brand.amber
        }
    }

    static func webhookColor(_ s: String) -> Color {
        switch s {
        case "active": return Brand.primary
        case "paused", "disabled": return Brand.error
        default: return Brand.amber
        }
    }
}

/// Badges that wrap onto the next line.
struct FlowRow<Item: Identifiable, Cell: View>: View {
    let items: [Item]
    @ViewBuilder let cell: (Item) -> Cell

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 6) { ForEach(items) { cell($0) } }
            VStack(alignment: .leading, spacing: 6) { ForEach(items) { cell($0) } }
        }
    }
}
