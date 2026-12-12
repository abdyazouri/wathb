import XCTest
@testable import Wathb

/// «المطابقة الأسبوعية»: the report as the server sends it.
final class ReconciliationTests: XCTestCase {
    func testDecodesTheReport() throws {
        let json = #"{"week_start": "2026-12-05", "week_end": "2026-12-11", "thresholds": {"wage_hours": 24, "support_days": 3},"#
            + #" "counts": {"wages_unconfirmed": 1, "fund_not_received": 0},"#
            + #" "sections": {"wages_unconfirmed": [{"section": "wages_unconfirmed", "id": "w1", "date": "2026-12-07","#
            + #" "business": {"id": 3, "name": "منشأة"}, "programme": "برنامج", "amount": 5000, "amount_display": "٥٠ ₪","#
            + #" "status": "AWAITING_ACK", "waiting_hours": 30, "reference": "JP-1", "detail": "فرصة", "worker_id": 9,"#
            + #" "worker_name": "عامل"}], "fund_not_received": []}}"#
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        let report = try d.decode(ReconciliationReport.self, from: Data(json.utf8))
        XCTAssertEqual(report.total, 1)
        XCTAssertEqual(report.thresholds.wageHours, 24)
        let item = try XCTUnwrap(report.sections["wages_unconfirmed"]?.first)
        XCTAssertEqual(item.amountDisplay, "٥٠ ₪")
        XCTAssertTrue(item.line.contains("منذ ٣٠ ساعة"))
        XCTAssertEqual(ReconciliationReport.title("fund_not_received"), "دعم الصندوق: «لم يصلني»")
        for key in ["wathb_unconfirmed", "wathb_not_received", "programme_returns_due"] {
            XCTAssertTrue(ReconciliationReport.order.contains(key), key)
            XCTAssertNotEqual(ReconciliationReport.title(key), key, key)
        }
    }
}
