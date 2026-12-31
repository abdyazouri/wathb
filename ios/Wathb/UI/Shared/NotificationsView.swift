import SwiftUI

struct NotificationsView: View {
    @State private var items: [AppNotification]?
    @State private var error: String?
    @State private var openJob: String?
    @State private var openApplicants: Job?
    @State private var openSupportPayments = false
    @State private var openReserve = false
    @State private var openOpportunities = false
    @State private var openAccount = false
    @State private var openAssignment: Assignment?
    @State private var openPlacement: Int?
    @State private var openSeat: Int?
    @State private var openPeriodPay: Int?
    @State private var openMyWork = false

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 8) {
                if let items {
                    if items.isEmpty {
                        MessageView(message: "لا توجد إشعارات")
                    }
                    ForEach(items) { n in
                        Button { open(n) } label: { row(n) }.buttonStyle(.plain)
                    }
                } else if let error {
                    MessageView(message: error, isError: true) { Task { await load() } }
                } else {
                    LoadingView().frame(height: 400)
                }
            }
            .padding(16)
        }
        .background(Brand.background)
        .refreshable { await load() }
        .task { await load() }
        .navigationTitle("الإشعارات")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if items?.contains(where: { !$0.isRead }) == true {
                ToolbarItem(placement: .topBarLeading) {
                    Button("قراءة الكل") {
                        Task { try? await API.markAllRead(); await load() }
                    }
                    .font(.wathb(15))
                }
            }
        }
        .navigationDestination(item: $openJob) { JobDetailView(jobId: $0) }
        .navigationDestination(item: $openApplicants) { ApplicantsView(job: $0) }
        .navigationDestination(isPresented: $openSupportPayments) { SupportPaymentsView() }
        .navigationDestination(isPresented: $openReserve) { ReserveBalanceView() }
        .navigationDestination(isPresented: $openOpportunities) {
            if business { BusinessJobsView() } else { JobsView() }
        }
        .navigationDestination(isPresented: $openAccount) {
            if business { BusinessProfileView() } else { WorkerProfileView() }
        }
        .navigationDestination(item: $openAssignment) { a in
            if business { BusinessAssignmentDetailView(initial: a) } else { AssignmentDetailView(initial: a) }
        }
        .navigationDestination(item: $openPlacement) { id in
            if business { HostPlacementView(placementId: id) } else { PlacementDetailView(placementId: id) }
        }
        .navigationDestination(item: $openSeat) { id in
            if business { HostSeatView(seatId: id) } else { SeatView(seatId: id) }
        }
        .navigationDestination(item: $openPeriodPay) { id in PeriodPayView(periodPayId: id) }
        .navigationDestination(isPresented: $openMyWork) { MyWorkView() }
    }

    private func row(_ n: AppNotification) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .top) {
                Text(n.title).font(.wathb(15, n.isRead ? .regular : .bold))
                Spacer()
                Text(ArabicFormat.date(n.createdAt)).font(.wathb(11)).foregroundStyle(Brand.muted)
            }
            if !n.body.isBlank {
                Text(n.body).font(.wathb(13)).foregroundStyle(Brand.muted).multilineTextAlignment(.leading)
            }
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(n.isRead ? Brand.border.opacity(0.4) : Brand.tertiary.opacity(0.15), in: RoundedRectangle(cornerRadius: 12))
    }

    private func load() async {
        do { items = try await API.notifications(); error = nil }
        catch { if items == nil { self.error = error.localizedDescription } }
    }

    private func open(_ n: AppNotification) {
        if !n.isRead {
            Task { _ = try? await API.markRead(n.id); await load() }
        }
        switch NotificationRouting.destination(type: n.notificationType, relatedModel: n.relatedModel,
                                               relatedId: n.relatedId, role: TokenStore.role) {
        case .supportPayments: openSupportPayments = true
        case .reserve: openReserve = true
        case .opportunities: openOpportunities = true
        case .account: openAccount = true
        case .assignment(let id): Task { if let a = try? await API.assignment(id) { openAssignment = a } }
        case .job(let id): openJob = id
        // A business opens the job's applicants (the job page is the worker's view).
        case .jobApplicants(let id): Task { if let job = try? await API.job(id) { openApplicants = job } }
        case .placement(let id): openPlacement = id
        case .seat(let id): openSeat = id
        case .periodPay(let id): openPeriodPay = id
        case .myWork: openMyWork = true
        case .list: break
        }
    }

    private var business: Bool { TokenStore.role == "BUSINESS" }
}

/// A role this version does not know (the session is kept; the account can sign out here).
struct OtherRoleView: View {
    let role: String
    @State private var deleting = false
    @State private var toast: String?

    var body: some View {
        VStack(spacing: 20) {
            Spacer()
            Text("وَثْب").font(.wathb(44, .black)).foregroundStyle(Brand.primary)
            Text("هذا الحساب غير مدعوم في هذه النسخة. حدّث التطبيق أو تواصل مع الدعم.")
                .font(.wathb(17)).multilineTextAlignment(.center)
            Spacer()
            AccountSection(deleting: $deleting, toast: $toast)
        }
        .padding(24)
        .background(Brand.background)
        .toast($toast)
    }
}
