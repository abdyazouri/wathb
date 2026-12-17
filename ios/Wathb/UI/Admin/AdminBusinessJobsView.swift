import SwiftUI

// MARK: - Job filters shared by «فرص العمل» and the business details

enum AdminJobFilter: String, CaseIterable, Hashable {
    case all, active, published, inProgress, completed, drafts, cancelled

    var title: String {
        switch self {
        case .all: return "الكل"
        case .active: return "فعّالة"
        case .published: return "منشورة"
        case .inProgress: return "قيد التنفيذ"
        case .completed: return "منتهية"
        case .drafts: return "مسودات"
        case .cancelled: return "ملغاة"
        }
    }

    /// Server statuses; empty means every status.
    var statuses: [String] {
        switch self {
        case .all: return []
        case .active: return ["PUBLISHED", "FILLED", "IN_PROGRESS"]
        case .published: return ["PUBLISHED"]
        case .inProgress: return ["IN_PROGRESS"]
        case .completed: return ["COMPLETED"]
        case .drafts: return ["DRAFT", "PENDING_REVIEW"]
        case .cancelled: return ["CANCELLED"]
        }
    }

    func matches(_ job: Job) -> Bool { statuses.isEmpty || statuses.contains(job.status) }

    static var chips: [(AdminJobFilter, String)] { allCases.map { ($0, $0.title) } }
}

extension Job {
    var isDraft: Bool { ["DRAFT", "PENDING_REVIEW"].contains(status) }
}

// MARK: - «فرص العمل»: every business's jobs

struct AdminJobsView: View {
    @State private var filter = AdminJobFilter.active
    @State private var jobs: [Job]?
    @State private var total = 0
    @State private var nextPage: Int?
    @State private var loadingMore = false
    @State private var error: String?

    var body: some View {
        VStack(spacing: 0) {
            FilterChips(options: AdminJobFilter.chips, selection: $filter)
            ScrollView {
                LazyVStack(spacing: 10) {
                    if let jobs {
                        if jobs.isEmpty { MessageView(message: "لا توجد فرص عمل") }
                        else { Text("العدد: \(total.arabic)").font(.wathb(13)).foregroundStyle(Brand.muted)
                                .frame(maxWidth: .infinity, alignment: .leading) }
                        ForEach(jobs) { job in
                            NavigationLink { AdminJobDetailView(job: job) } label: { AdminJobRow(job: job, showBusiness: true) }
                                .buttonStyle(.plain)
                        }
                        if nextPage != nil {
                            Button("عرض المزيد") { Task { await loadMore() } }
                                .buttonStyle(OutlineButtonStyle()).disabled(loadingMore)
                        }
                    } else if let error {
                        MessageView(message: error, isError: true) { Task { await load() } }
                    } else {
                        LoadingView().frame(height: 300)
                    }
                }
                .padding(.horizontal, 16).padding(.bottom, 16)
            }
            .refreshable { await load() }
        }
        .background(Brand.background)
        .task(id: filter) { await load() }
        .navigationTitle("فرص العمل")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func load() async {
        do {
            let page = try await API.adminJobs(statuses: filter.statuses, page: 1)
            jobs = page.results; total = page.count; nextPage = page.next == nil ? nil : 2; error = nil
        } catch {
            jobs = nil; self.error = error.localizedDescription
        }
    }

    private func loadMore() async {
        guard let page = nextPage else { return }
        loadingMore = true
        defer { loadingMore = false }
        do {
            let result = try await API.adminJobs(statuses: filter.statuses, page: page)
            jobs = (jobs ?? []) + result.results
            nextPage = result.next == nil ? nil : page + 1
        } catch {}
    }
}

struct AdminJobRow: View {
    let job: Job
    var showBusiness = false

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .top) {
                Text(job.title).font(.wathb(16, .medium))
                Spacer()
                StatusBadge(text: StatusLabels.label(StatusLabels.job, job.status), color: AdminLabels.jobColor(job.status))
            }
            if showBusiness { Text(job.businessName).font(.wathb(14)).foregroundStyle(Brand.muted) }
            Text("\(ArabicFormat.date(job.workDate)) · \(ArabicFormat.time(job.startTime)) – \(ArabicFormat.time(job.endTime))")
                .font(.wathb(13)).foregroundStyle(Brand.muted)
            Text("\(ArabicFormat.wage(job.wageAmount, currency: job.wageCurrency, basis: job.wageBasis)) · \(job.numWorkersNeeded.arabic) عمال · \(job.locationCity)")
                .font(.wathb(13)).foregroundStyle(Brand.muted)
            SupportBadge(support: job.support)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .card()
    }
}

/// Read-only terms of any job; a draft can be published on behalf of its business from here.
struct AdminJobDetailView: View {
    let job: Job
    @State private var published = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    StatusBadge(text: StatusLabels.label(StatusLabels.job, published ? "PUBLISHED" : job.status),
                                color: AdminLabels.jobColor(published ? "PUBLISHED" : job.status))
                    Spacer()
                }
                JobTermsView(job: job)
                if job.isDraft && !published {
                    NavigationLink {
                        AdminPublishConfirmView(job: job) { published = true }
                    } label: { Text("نشر نيابة عن المنشأة") }
                    .buttonStyle(PrimaryButtonStyle())
                    .padding(.top, 8)
                }
                if published { Text("نُشرت فرصة العمل وأُبلغت المنشأة").font(.wathb(14)).foregroundStyle(Brand.primary) }
                if !job.isDraft || published {
                    NavigationLink { AdminApplicantsView(job: job) } label: { Label("المتقدّمون (نيابة عن المنشأة)", systemImage: "person.2") }
                        .buttonStyle(OutlineButtonStyle())
                        .padding(.top, 8)
                }
            }
            .padding(20)
        }
        .background(Brand.background)
        .navigationTitle("تفاصيل فرصة العمل")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// The full terms of a job: date, hours, wage, workers, address and every condition.
struct JobTermsView: View {
    let job: Job

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(job.title).font(.wathb(20, .bold))
            DetailRow(label: "المنشأة", value: job.businessName)
            Divider()
            DetailRow(label: "تاريخ العمل", value: ArabicFormat.date(job.workDate))
            DetailRow(label: "الساعات", value: "\(ArabicFormat.time(job.startTime)) – \(ArabicFormat.time(job.endTime))")
            DetailRow(label: "الأجر", value: ArabicFormat.wage(job.wageAmount, currency: job.wageCurrency, basis: job.wageBasis))
            DetailRow(label: "عدد العمال", value: job.numWorkersNeeded.arabic)
            DetailRow(label: "المدينة", value: job.locationCity)
            DetailRow(label: "العنوان", value: job.locationAddress)
            DetailRow(label: "الدفع", value: job.support?.supported == true ? "يدفعه وَثْب كاملًا من الرصيد المحجوز"
                                                                         : "عبر Jawwal Pay يوم العمل نفسه")
            SupportBadge(support: job.support)
            if job.isFunded { DetailRow(label: "التمويل", value: "ممولة من صندوق دعم العمال") }

            section("وصف فرصة العمل", job.description)
            section("المهارات المطلوبة", job.requiredSkills)
            section("اشتراطات الحضور", job.attendanceRequirements)
            section("سياسة الإلغاء", job.cancellationPolicy)
            section("شروط إضافية", job.additionalConditions)
        }
    }

    @ViewBuilder private func section(_ title: String, _ text: String?) -> some View {
        if let text, !text.isBlank {
            Divider()
            Text(title).font(.wathb(15, .bold))
            Text(text).font(.wathb(15))
        }
    }
}

// MARK: - «المنشآت» → business details → its jobs, worked on behalf of the business

/// Shown inside the business details: every job of the business by status; add a job as a draft,
/// and publish its drafts after confirming the terms.
struct AdminBusinessJobsSection: View {
    let business: AdminBusiness
    @State private var filter = AdminJobFilter.all
    @State private var jobs: [Job]?
    @State private var error: String?
    @State private var message: String?

    private var approved: Bool { business.verificationStatus == "APPROVED" }
    private var shown: [Job] { (jobs ?? []).filter(filter.matches) }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Divider().padding(.vertical, 6)
            Text("فرص عمل المنشأة").font(.wathb(17, .bold))

            if approved {
                NavigationLink {
                    AdminJobFormView(business: business) { message = "حُفظت فرصة العمل مسودة وأُبلغت المنشأة" }
                } label: {
                    Label("إضافة فرصة عمل نيابة عن المنشأة", systemImage: "plus")
                }
                .buttonStyle(OutlineButtonStyle())
            } else {
                Text("تُضاف فرص العمل وتُنشر للمنشآت الموافق عليها فقط.").font(.wathb(14)).foregroundStyle(Brand.muted)
            }
            if let message { Text(message).font(.wathb(14)).foregroundStyle(Brand.primary) }

            if let jobs {
                FilterChips(options: AdminJobFilter.chips.map { f, title in
                    (f, "\(title) (\(jobs.filter(f.matches).count.arabic))")
                }, selection: $filter)
                .padding(.horizontal, -16)
                if shown.isEmpty {
                    Text("لا توجد فرص عمل").font(.wathb(14)).foregroundStyle(Brand.muted)
                }
                ForEach(shown) { row($0) }
            } else if let error {
                MessageView(message: error, isError: true) { Task { await load() } }
            } else {
                LoadingView().frame(height: 80)
            }
        }
        // Also reloads when coming back from the form or a publish.
        .onAppear { Task { await load() } }
    }

    @ViewBuilder private func row(_ job: Job) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            NavigationLink { AdminJobDetailView(job: job) } label: { AdminJobRow(job: job) }
                .buttonStyle(.plain)
            if job.isDraft && approved {
                NavigationLink {
                    AdminPublishConfirmView(job: job) {
                        message = "نُشرت فرصة العمل وأُبلغت المنشأة"
                    }
                } label: {
                    Text("نشر نيابة عن المنشأة")
                }
                .buttonStyle(PrimaryButtonStyle())
            }
        }
    }

    private func load() async {
        do { jobs = try await API.adminBusinessJobs(business.id); error = nil }
        catch { if jobs == nil { self.error = error.localizedDescription } }
    }
}

/// «إضافة فرصة عمل نيابة عن المنشأة»: the business's own form; the server validates it the same way and keeps it a draft.
struct AdminJobFormView: View {
    let business: AdminBusiness
    let onSaved: () -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        JobForm(buttonTitle: "حفظ كمسودة",
                footnote: "تُحفظ فرصة العمل مسودة باسم المنشأة ويصل إشعار لصاحبها. لا تُنشر إلا بعد مراجعة الشروط وتأكيدها من قائمة المسودات.",
                businessId: business.id) { request in
            do {
                _ = try await API.adminCreateJob(business.id, request)
                onSaved()
                dismiss()
                return nil
            } catch let e as APIError where e.status == 403 {
                return "المنشأة غير موافق عليها أو موقوفة، أو ليس لديك صلاحية إدارية"
            } catch {
                return error.localizedDescription
            }
        }
        .navigationTitle(business.legalName)
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// The full terms, confirmed before publishing. Only this exact version is published.
struct AdminPublishConfirmView: View {
    let job: Job
    let onPublished: () -> Void
    @State private var reason = ""
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                Text("راجع الشروط قبل النشر").font(.wathb(15)).foregroundStyle(Brand.muted)
                JobTermsView(job: job)

                Divider().padding(.vertical, 4)
                FormField(label: "سبب النشر نيابة عن المنشأة (اختياري)", text: $reason)
                Text("لا تكتب اسمًا أو رقم هاتف في الملاحظة").font(.wathb(12)).foregroundStyle(Brand.muted)
                Text("بعد النشر يرى العمال فرصة العمل فورًا ويصل إشعار للمنشأة.").font(.wathb(13)).foregroundStyle(Brand.muted)
                if let error { Text(error).font(.wathb(14)).foregroundStyle(Brand.error) }
                LoadingButton(title: "تأكيد النشر", loading: busy) { publish() }.padding(.top, 8)
            }
            .padding(20)
        }
        .background(Brand.background)
        .navigationTitle("تأكيد النشر")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func publish() {
        guard let version = job.version else { error = "تعذّر قراءة نسخة فرصة العمل. ارجع وأعد فتحها."; return }
        busy = true
        Task {
            defer { busy = false }
            do {
                _ = try await API.adminPublishJob(job.id, version: version, reason: reason.trimmed)
                onPublished()
                dismiss()
            } catch let e as APIError where e.status == 409 {
                error = "تغيّرت شروط فرصة العمل بعد فتح هذه الشاشة. ارجع وأعد فتحها لمراجعة الشروط الجديدة."
            } catch let e as APIError where e.status == 403 {
                error = "ليس لديك صلاحية إدارية"
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}
