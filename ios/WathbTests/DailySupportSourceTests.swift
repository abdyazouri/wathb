import XCTest
@testable import Wathb

/// «دفعات الدعم»: the daily card names who pays («وَثْب يدفع عنكم» or the fund).
final class DailySupportSourceTests: XCTestCase {
    private func day(_ extra: String) throws -> DailySupportDay {
        let json = #"{"id": "1-2-20261207", "payment_id": 4, "date": "2026-12-07", "programme": {"id": 1, "name": "ب"},"#
            + #" "workers": 1, "amount": 2500, "amount_display": "٢٥ ₪", "state": "PAID", "state_display": "وصلتكم","#
            + #" "paid_at": null, "reference": null, "status": null, "status_display": null, "responded_at": null,"#
            + #" "can_respond": false"# + extra + "}"
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        return try d.decode(DailySupportDay.self, from: Data(json.utf8))
    }

    func testTheTitleTheServerSends() throws {
        XCTAssertEqual(try day(#", "source_display": "دعم يومي من جمعية الأمل، يدفعه وَثْب""#).title,
                       "دعم يومي من جمعية الأمل، يدفعه وَثْب")
    }

    func testAnOlderServerMeansTheFund() throws {
        XCTAssertEqual(try day("").title, "دعم يومي من صندوق وَثْب")
    }
}
