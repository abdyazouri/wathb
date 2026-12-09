import SwiftUI
import MapKit

struct JobDetailView: View {
    let jobId: String

    enum ApplyState: Equatable { case idle, loading, applied, alreadyApplied }

    @State private var job: Job?
    @State private var error: String?
    @State private var coverNote = ""
    @State private var applyState = ApplyState.idle
    @State private var toast: String?
    @State private var reporting = false
    @State private var confirmBlock = false
    @State private var blocking = false
    @Environment(\.openURL) private var openURL
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ScrollView {
            if let job {
                content(job)
            } else if let error {
                MessageView(message: error, isError: true) { Task { await load() } }
            } else {
                LoadingView().frame(height: 400)
            }
        }
        .background(Brand.background)
        .refreshable { await load() }
        .safeAreaInset(edge: .bottom) {
            if job?.status == "PUBLISHED" { applyBar }
        }
        .navigationTitle("تفاصيل فرصة العمل")
        .navigationBarTitleDisplayMode(.inline)
        .task { if job == nil { await load() } }
        .toolbar {
            if job != nil {
                ToolbarItem(placement: .topBarTrailing) {
                    Menu {
                        Button { reporting = true } label: { Label("إبلاغ عن هذه الفرصة", systemImage: "flag") }
                        Button(role: .destructive) { confirmBlock = true } label: {
                            Label("حظر هذه المنشأة", systemImage: "hand.raised")
                        }
                    } label: {
                        Image(systemName: "ellipsis.circle").accessibilityLabel("خيارات أخرى")
                    }
                    .disabled(blocking)
                }
            }
        }
        .sheet(isPresented: $reporting) {
            ReportSheet(title: "إبلاغ عن هذه الفرصة") { reason, note, _ in
                let r = try await API.reportJob(jobId, reason: reason, note: note)
                toast = r.detail ?? ReportRules.received
            }
        }
        .alert("حظر هذه المنشأة؟", isPresented: $confirmBlock) {
            Button("حظر", role: .destructive, action: block)
            Button("إلغاء", role: .cancel) {}
        } message: {
            Text(ReportRules.blockBusinessExplanation)
        }
        .toast($toast)
    }

    private func content(_ job: Job) -> some View {
        let coordinate = CityCoordinates.of(job.locationCity)
        return VStack(alignment: .leading, spacing: 12) {
            Text(job.title).font(.wathb(22, .bold))
            Text(job.businessName).font(.wathb(15)).foregroundStyle(Brand.muted)
            if let note = job.programmeNote, !note.isBlank { SupportedLabel(text: note) }
            Divider()
            Map(initialPosition: .region(MKCoordinateRegion(center: coordinate,
                                                            latitudinalMeters: 1500, longitudinalMeters: 1500))) {
                Marker(job.title, coordinate: coordinate).tint(Brand.deepTeal)
            }
            .frame(height: 200)
            .clipShape(RoundedRectangle(cornerRadius: 12))
            Button("افتح في الخرائط") {
                let item = MKMapItem(placemark: MKPlacemark(coordinate: coordinate))
                item.name = job.title
                item.openInMaps()
            }
            .buttonStyle(OutlineButtonStyle())

            DetailRow(label: "الموقع", value: "\(job.locationCity) — \(job.locationAddress)")
            DetailRow(label: "تاريخ العمل", value: ArabicFormat.date(job.workDate))
            DetailRow(label: "الوقت", value: "\(ArabicFormat.time(job.startTime)) – \(ArabicFormat.time(job.endTime))")
            DetailRow(label: "عدد العمال المطلوبين", value: job.numWorkersNeeded.arabic)
            Divider()
            DetailRow(label: "الأجر", value: ArabicFormat.wage(job.wageAmount, currency: job.wageCurrency, basis: job.wageBasis))
            DetailRow(label: "الدفع", value: "يوميًا، فور انتهاء العمل")

            section("وصف فرصة العمل", job.description)
            section("المهارات المطلوبة", job.requiredSkills)
            section("اشتراطات الحضور", job.attendanceRequirements)
            if job.isFunded {
                Divider()
                Text("فرصة العمل هذه ممولة من خلال صندوق دعم العمال").font(.wathb(15)).foregroundStyle(Brand.secondary)
            }
        }
        .padding(16)
    }

    @ViewBuilder
    private func section(_ title: String, _ text: String) -> some View {
        if !text.isBlank {
            Divider()
            Text(title).font(.wathb(16, .bold))
            Text(text).font(.wathb(15))
        }
    }

    private var applyBar: some View {
        VStack(spacing: 8) {
            if applyState == .idle || applyState == .loading {
                TextField("ملاحظة لصاحب العمل (اختياري)", text: $coverNote)
                    .font(.wathb(15))
                    .fieldBox()
            }
            switch applyState {
            case .applied:
                Button("تم تقديم طلبك ✓") {}.buttonStyle(PrimaryButtonStyle()).disabled(true)
            case .alreadyApplied:
                Button("تقدّمت لفرصة العمل هذه من قبل") {}.buttonStyle(PrimaryButtonStyle()).disabled(true)
            default:
                LoadingButton(title: "تقدّم لفرصة العمل", loading: applyState == .loading, action: apply)
            }
        }
        .padding(.horizontal, 16).padding(.vertical, 12)
        .background(.bar)
    }

    private func load() async {
        do { job = try await API.job(jobId); error = nil }
        catch { if job == nil { self.error = error.localizedDescription } }
    }

    /// «حظر هذه المنشأة»: back to the list, which reloads without this business's opportunities.
    private func block() {
        blocking = true
        Task {
            do {
                _ = try await API.blockJobBusiness(jobId)
                NotificationCenter.default.post(name: .businessBlocked, object: nil)
                Session.shared.homeToast = "تم حظر المنشأة"
                dismiss()
            } catch {
                blocking = false
                toast = error.localizedDescription
            }
        }
    }

    private func apply() {
        applyState = .loading
        Task {
            do {
                _ = try await API.apply(jobId: jobId, coverNote: coverNote.trimmed)
                applyState = .applied
                toast = "تم تقديم طلبك بنجاح"
            } catch let e as APIError where e.status == 409 {
                applyState = .alreadyApplied
                toast = "لقد تقدّمت لفرصة العمل هذه من قبل"
            } catch let e as APIError where e.status == 403 {
                applyState = .idle
                toast = "غير مصرح لك بالتقدم لفرصة العمل هذه"
            } catch {
                applyState = .idle
                toast = error.localizedDescription
            }
        }
    }
}
