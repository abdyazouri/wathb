import SwiftUI

/// The job form a business fills in. Payment is always Jawwal Pay, set by the server — nothing to choose.
/// Shared by «نشر فرصة عمل جديدة» (the business) and «إضافة فرصة عمل نيابة عن المنشأة» (an admin).
struct JobForm: View {
    let buttonTitle: String
    var footnote = AppRules.text("job_payment_footnote", "يُدفع الأجر عبر Jawwal Pay يوم العمل نفسه.")
    /// An admin acting for a business: the sector list marks that business's own as the default.
    var businessId: Int? = nil
    /// Sends the request; returns an error message to show, or nil when it worked.
    let onSubmit: (JobCreateRequest) async -> String?

    @State private var title = ""
    @State private var description = ""
    @State private var city = ""
    @State private var address = ""
    @State private var workDate = Calendar.current.date(byAdding: .day, value: 1, to: Date()) ?? Date()
    @State private var start = JobForm.time(hour: 8)
    @State private var end = JobForm.time(hour: 16)
    @State private var workers = "١"
    @State private var wage = ""
    @State private var basis = "PER_DAY"
    @State private var sectors: [Sector] = []
    @State private var sector = ""
    @State private var busy = false
    @State private var toast: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                FormField(label: "عنوان فرصة العمل", text: $title)
                VStack(alignment: .leading, spacing: 6) {
                    Text("وصف فرصة العمل").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
                    TextField("", text: $description, axis: .vertical)
                        .font(.wathb(17)).lineLimit(2...5)
                        .padding(.vertical, 12).fieldBox()
                }
                if !sectors.isEmpty {
                    MenuField(label: "القطاع", selection: $sector, options: sectors.map { ($0.value, $0.label) })
                }
                FormField(label: "المدينة", text: $city, contentType: .addressCity)
                FormField(label: "العنوان التفصيلي", text: $address, contentType: .streetAddressLine1)

                VStack(spacing: 10) {
                    DatePicker("تاريخ العمل", selection: $workDate, in: Calendar.current.startOfDay(for: Date())...,
                               displayedComponents: .date)
                    DatePicker("وقت البداية", selection: $start, displayedComponents: .hourAndMinute)
                    DatePicker("وقت النهاية", selection: $end, displayedComponents: .hourAndMinute)
                }
                .font(.wathb(16))
                .environment(\.locale, .arabicDigits)
                .padding(14)
                .background(Brand.field, in: RoundedRectangle(cornerRadius: 12))
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(Brand.border))

                FormField(label: "عدد العمال المطلوبين", text: $workers, keyboard: .numberPad, arabicDigits: true)
                FormField(label: "الأجر (بالشيكل الكامل)", text: $wage, keyboard: .numberPad, arabicDigits: true)

                Text("أساس الأجر").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
                Picker("أساس الأجر", selection: $basis) {
                    ForEach(AppRules.options("wage_basis", [("PER_DAY", "يومي"), ("PER_HOUR", "بالساعة"), ("PER_TASK", "بالمهمة")]),
                            id: \.0) { Text($0.1).tag($0.0) }
                }
                .pickerStyle(.segmented)

                Text(footnote).font(.wathb(13)).foregroundStyle(Brand.muted)

                LoadingButton(title: buttonTitle, loading: busy, action: submit).padding(.top, 8)
            }
            .padding(16)
        }
        // Room under the button: it scrolls clear of the floating tab bar with space to spare.
        .contentMargins(.bottom, 24, for: .scrollContent)
        .scrollDismissesKeyboard(.interactively)
        .background(Brand.background)
        .toast($toast)
        .task { await loadSectors() }
    }

    /// The sectors come from the server; the form starts on the business's own. Without them the server picks it.
    private func loadSectors() async {
        guard sectors.isEmpty, let list = try? await API.sectors(business: businessId) else { return }
        sectors = list
        if sector.isEmpty { sector = list.first { $0.default == true }?.value ?? "" }
    }

    private static func time(hour: Int) -> Date {
        Calendar.current.date(bySettingHour: hour, minute: 0, second: 0, of: Date()) ?? Date()
    }

    /// The date and times as picked on the wall clock (Gaza is the server's zone).
    private func format(_ date: Date, _ pattern: String) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.calendar = Calendar(identifier: .gregorian)
        f.timeZone = .current
        f.dateFormat = pattern
        return f.string(from: date)
    }

    private func submit() {
        let shekels = Int(wage.asciiDigits) ?? 0
        let count = Int(workers.asciiDigits) ?? 0
        guard !title.isBlank, !city.isBlank, !address.isBlank else { toast = "يرجى ملء العنوان والمدينة والعنوان التفصيلي"; return }
        guard shekels > 0 else { toast = "اكتب الأجر بالشيكل"; return }
        guard count > 0 else { toast = "اكتب عدد العمال"; return }
        let request = JobCreateRequest(
            title: title.trimmed, description: description.trimmed,
            locationAddress: address.trimmed, locationCity: city.trimmed,
            workDate: format(workDate, "yyyy-MM-dd"), startTime: format(start, "HH:mm"), endTime: format(end, "HH:mm"),
            numWorkersNeeded: count, wageAmount: shekels * 100, wageBasis: basis,
            category: sector.isEmpty ? nil : sector)
        busy = true
        Task {
            defer { busy = false }
            if let message = await onSubmit(request) { toast = message }
        }
    }
}

/// «نشر فرصة عمل جديدة» for the business: creates the job, then publishes it.
struct JobCreateView: View {
    @Environment(BusinessNav.self) private var nav

    var body: some View {
        JobForm(buttonTitle: "نشر فرصة العمل") { request in
            let draft: Job
            do { draft = try await APIClient.shared.post("jobs/", request) }
            catch let e as APIError where e.status == 403 {
                return "حسابك لم يتم التحقق منه بعد. يرجى انتظار موافقة الإدارة."
            } catch { return error.localizedDescription }
            do {
                _ = try await API.publish(draft.id)
                nav.back()
                return nil
            } catch {
                // The draft is saved; it can be published later from «فرص العمل».
                Task { try? await Task.sleep(for: .seconds(2)); nav.back() }
                return "حُفظت فرصة العمل كمسودة ولم تُنشر: \(error.localizedDescription)"
            }
        }
        .navigationTitle("نشر فرصة عمل جديدة")
        .navigationBarTitleDisplayMode(.inline)
    }
}
