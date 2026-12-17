import XCTest
@testable import Wathb

/// Paying through a provider is drawn from what the server sends: the payment card and the payout buttons decode,
/// are absent by default, and the QR code renders.
final class ServerCardTests: XCTestCase {
    private let decoder: JSONDecoder = {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d
    }()

    func testTheCardAndActionsDecode() throws {
        let card = try decoder.decode(ServerCard.self, from: Data(#"{"title": "ادفع", "status_display": "بانتظار الدفع", "lines": [{"label": "رمز الدفع", "value": "AB12", "copy": "AB12"}, {"label": "المرجع", "value": "R-1", "copy": null}], "qr": "AB12", "note": "ن", "button": {"label": "افتح", "url": "https://example.com"}, "expires_at": null, "refresh_label": "تحقّق"}"#.utf8))
        XCTAssertEqual(card.lines.first?.copy, "AB12")
        XCTAssertNil(card.lines.last?.copy)
        XCTAssertNotNil(ServerCardView.qrImage(card.qr ?? ""))
        let actions = try decoder.decode([ServerAction].self, from: Data(#"[{"key": "send_provider", "label": "حوّل", "confirm": "متأكد؟", "style": "primary"}]"#.utf8))
        XCTAssertEqual(actions.first?.key, "send_provider")
    }

    func testTheOpportunitysSupportDecodes() throws {
        let support = try decoder.decode(JobSupport.self, from: Data(#"{"supported": false, "text": "غير مدعومة: أجرها ٤٨ ₪"}"#.utf8))
        XCTAssertFalse(support.supported)
        XCTAssertTrue(support.text.hasPrefix("غير مدعومة"))
    }

    func testAbsentByDefault() throws {
        let info = #"{"wage_id": "w", "mode": "manual", "status": "DUE", "payable": true, "amount": 5000, "amount_display": "50 ₪", "job_title": "ف", "worker_name": "ع", "worker_wallet": "0599", "business_wallet": null, "needs_wallet": false, "attempt": null, "collect": null}"#
        XCTAssertNil(try decoder.decode(PaymentInfo.self, from: Data(info.utf8)).collect)
    }
}
