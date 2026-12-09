import XCTest
@testable import Wathb

/// «دفعات الدعم»: weekly and daily support in one list, newest first.
final class SupportItemTests: XCTestCase {
    private func weekly(_ id: String, recorded: String) -> SupportPayment {
        SupportPayment(id: id, institution: "مؤسسة", programme: nil, weekNumber: 1, weekStart: "2026-11-28",
                       weekEnd: "2026-12-04", verifiedDays: 3, amount: 6000, amountDisplay: "60 ILS", reference: nil,
                       status: "PENDING", statusDisplay: "بانتظار تأكيدك", recordedAt: recorded, respondedAt: nil)
    }

    private func daily(_ date: String, paid: String?) -> DailySupportDay {
        DailySupportDay(id: date, paymentId: paid == nil ? nil : 1, date: date,
                        programme: .init(id: 1, name: "برنامج"), workers: 2, amount: 4000, amountDisplay: "40 ILS",
                        state: paid == nil ? "WAITING" : "PAID", stateDisplay: "", paidAt: paid, reference: nil,
                        status: paid == nil ? nil : "PENDING", statusDisplay: nil, respondedAt: nil,
                        canRespond: paid != nil)
    }

    func testNewestFirst() {
        let items = SupportItem.merged(
            weekly: [weekly("w1", recorded: "2026-12-05T10:00:00+00:00")],
            daily: [daily("2026-12-07", paid: nil), daily("2026-12-03", paid: "2026-12-04T09:00:00+00:00")])
        XCTAssertEqual(items.map(\.id), ["d-2026-12-07", "w-w1", "d-2026-12-03"])
    }

    func testEitherListAlone() {
        XCTAssertEqual(SupportItem.merged(weekly: [], daily: []).count, 0)
        XCTAssertEqual(SupportItem.merged(weekly: [weekly("w1", recorded: "2026-12-05")], daily: []).map(\.id),
                       ["w-w1"])
    }
}
