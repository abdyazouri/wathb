import SwiftUI

/// The demo service only (app/config demo_mode): walk this «وَثْب يدفع عنكم» programme's reserve cycle in one sitting
/// (backend reserve/demo.py). Each press moves the programme's clock to the next point (the request, the transfer
/// deadline, the end of a work day, 24 hours later, the week's close) and runs the real cycle there. Audited.
struct DemoReserveClockSection: View {
    let programmeId: Int
    let onMoved: () -> Void
    @State private var state: DemoClockState?
    @State private var error: String?
    @State private var busy = false
    @State private var toast: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            SectionHeading(title: "دورة الرصيد المحجوز (عرض)")
            if let state {
                Text("وقت العرض: \(state.nowDisplay)").font(.wathb(14, .medium))
                if let week = state.week {
                    Text("أسبوع \(ArabicFormat.date(week.firstDay)) – \(ArabicFormat.date(week.lastDay)): \(week.statusDisplay)")
                        .font(.wathb(14))
                    ForEach(week.seats + week.payouts, id: \.self) { Text("• \($0)").font(.wathb(13)).foregroundStyle(Brand.muted) }
                    if week.refundsDue > 0 {
                        Text("• إعادات مستحقة: \(week.refundsDue.arabic)").font(.wathb(13)).foregroundStyle(Brand.muted)
                    }
                }
                if let next = state.next {
                    LoadingButton(title: "انتقل إلى: \(next.label)", loading: busy, color: Brand.secondary) { move() }
                    Text("يصير وقت العرض \(next.atDisplay)، وتجري الدورة الحقيقية عنده.").font(.wathb(12)).foregroundStyle(Brand.muted)
                } else {
                    Note(text: "انتهت أسابيع البرنامج.", background: Brand.note)
                }
            } else if let error {
                MessageView(message: error, isError: true) { Task { await load() } }
            } else {
                WakingLoadingView()
            }
            Text("على الخادم التجريبي فقط، وكل نقلة مسجّلة في سجل التدقيق.").font(.wathb(12)).foregroundStyle(Brand.muted)
        }
        .task { await load() }
        .toast($toast)
    }

    private func load() async {
        do { state = try await API.demoClock(programme: programmeId); error = nil }
        catch { self.error = error.localizedDescription }
    }

    private func move() {
        busy = true
        Task {
            defer { busy = false }
            do {
                let moved = try await API.moveDemoClock(programme: programmeId)
                state = moved
                toast = "تم: \(moved.label ?? "")"
                onMoved()
            } catch { toast = error.localizedDescription }
        }
    }
}

struct DemoClockState: Decodable {
    struct Next: Decodable { let step: String; let label: String; let at: String; let atDisplay: String }
    struct Week: Decodable {
        let firstDay: String
        let lastDay: String
        let status: String
        let statusDisplay: String
        let seats: [String]
        let payouts: [String]
        let refundsDue: Int
    }
    let nowDisplay: String
    let next: Next?
    let week: Week?
    var label: String? = nil
}

struct DemoClockRequest: Encodable { let programme: Int }

extension API {
    static func demoClock(programme: Int) async throws -> DemoClockState {
        try await APIClient.shared.get("admin/demo/reserve-clock/", query: ["programme": String(programme)])
    }

    static func moveDemoClock(programme: Int) async throws -> DemoClockState {
        try await APIClient.shared.post("admin/demo/reserve-clock/", DemoClockRequest(programme: programme))
    }
}
