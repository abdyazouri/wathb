import SwiftUI

/// The admin acts for a business on its opportunity's applicants: the same list and order the business sees, and
/// «عرض فرصة العمل» / «رفض» under exactly its rules (backend jobs.views.decide_application). Audited with the admin as
/// actor on behalf of the business, and the business is told.
struct AdminApplicantsView: View {
    let job: Job
    @State private var applicants: [JobApplication]?
    @State private var error: String?
    @State private var busy = false
    @State private var toast: String?
    @State private var confirming: (app: JobApplication, action: String)?

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 10) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(job.title).font(.wathb(18, .bold))
                    Text("\(job.locationCity) · \(ArabicFormat.date(job.workDate)) · \(ArabicFormat.time(job.startTime))")
                        .font(.wathb(14)).foregroundStyle(Brand.muted)
                    Note(text: "تقرّر هنا نيابة عن المنشأة، بقواعدها نفسها. يُسجَّل القرار باسمك، وتصل المنشأة إشعارًا.",
                         background: Brand.note)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                if let applicants {
                    if applicants.isEmpty { MessageView(message: "لا توجد طلبات لفرصة العمل هذه بعد") }
                    ForEach(applicants) { card($0) }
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
        .navigationTitle("المتقدّمون")
        .navigationBarTitleDisplayMode(.inline)
        .toast($toast)
        .alert(confirming?.action == "offer" ? "عرض فرصة العمل نيابة عن المنشأة؟" : "رفض الطلب نيابة عن المنشأة؟",
               isPresented: Binding(get: { confirming != nil }, set: { if !$0 { confirming = nil } })) {
            Button("نعم") { if let c = confirming { act(c.app, c.action) } }
            Button("إلغاء", role: .cancel) {}
        } message: {
            Text("\(confirming?.app.workerName ?? "العامل") · \(job.title)")
        }
    }

    private func card(_ app: JobApplication) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(app.workerName ?? "—").font(.wathb(16, .medium))
                    if let phone = app.workerPhone, !phone.isEmpty {
                        Text(phone.localPhone).font(.wathb(13)).foregroundStyle(Brand.muted)
                    }
                }
                Spacer()
                Text(ApplicantsView.label(app.status)).font(.wathb(12, .medium)).foregroundStyle(ApplicantsView.color(app.status))
            }
            if !app.coverNote.isBlank { Text(app.coverNote).font(.wathb(14)).foregroundStyle(Brand.muted) }
            Text("تاريخ التقديم: \(ArabicFormat.date(app.appliedAt))").font(.wathb(12)).foregroundStyle(Brand.muted)
            switch app.status {
            case "PENDING":
                HStack(spacing: 8) {
                    Button("عرض فرصة العمل") { confirming = (app, "offer") }.buttonStyle(PrimaryButtonStyle())
                    Button("رفض") { confirming = (app, "reject") }.buttonStyle(OutlineButtonStyle(color: Brand.error))
                }
                .disabled(busy)
            case "OFFERED":
                Button("سحب العرض") { confirming = (app, "reject") }.buttonStyle(OutlineButtonStyle(color: Brand.error)).disabled(busy)
            default:
                EmptyView()
            }
        }
        .card()
    }

    private func load() async {
        do { applicants = try await API.adminApplicants(jobId: job.id); error = nil }
        catch { if applicants == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }

    private func act(_ app: JobApplication, _ action: String) {
        busy = true
        Task {
            defer { busy = false }
            do {
                _ = try await API.adminApplicationAction(jobId: job.id, applicationId: app.id, action: action)
                toast = action == "offer" ? "أُرسل العرض للعامل، وأُبلغت المنشأة" : "رُفض الطلب، وأُبلغت المنشأة"
                await load()
            } catch { toast = error.localizedDescription }
        }
    }
}
