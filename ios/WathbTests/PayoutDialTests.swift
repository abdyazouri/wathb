import XCTest
@testable import Wathb

/// «الأجور المستحقة» with Jawwal Pay's transfer code (backend wages/payments/collect.py, action "jawwal_ussd"; android
/// PayoutDialTest): by business, a dial button per worker, a business's workers one after another, never a dial on the demo.
final class PayoutDialTests: XCTestCase {
    private func code(_ id: Int) -> String { "*268*1*059911100\(id)*50#" }

    private func dial(_ id: Int, demo: Bool = false) -> String {
        let url = demo ? "null" : "\"tel:\(code(id).replacingOccurrences(of: "#", with: "%23"))\""
        let note = demo ? "\"الخدمة التجريبية: لا يُفتح الاتصال\"" : "null"
        return #"{"key": "jawwal_ussd", "label": "حوّل عبر Jawwal Pay", "style": "primary", "confirm": "اطلب هذا الرمز","#
            + #" "url": \#(url), "code": "\#(code(id))", "note": \#(note)}"#
    }

    private func payout(_ id: Int, business: Int, status: String = "QUEUED", actions: String = "[]") throws -> ReservePayout {
        let json = #"{"id": \#(id), "status": "\#(status)", "status_display": "س", "short_reason": "", "work_date": "2026-12-19","#
            + #" "programme": {"id": 1, "name": "ب"}, "business": {"id": \#(business), "name": "منشأة \#(business)"},"#
            + #" "worker": {"id": "\#(id)", "name": "عامل \#(id)"}, "wage": {"amount": 5000, "display": "50 ₪"},"#
            + #" "business_share": {"amount": 3000, "display": "30 ₪"}, "support_share": {"amount": 2000, "display": "20 ₪"},"#
            + #" "payee_wallet": "+97059911100\#(id)", "payee_provider": "JAWWAL_PAY", "payee_provider_name": "Jawwal Pay","#
            + #" "due_at": "2026-12-19T16:00:00+00:00", "overdue": false, "actions": \#(actions), "wage_status": "DUE","#
            + #" "transfers": []}"#
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        return try d.decode(ReservePayout.self, from: Data(json.utf8))
    }

    private func dialable(_ id: Int, business: Int) throws -> ReservePayout {
        try payout(id, business: business, actions: "[\(dial(id))]")
    }

    func testTheDialActionIsDrawnApart() throws {
        let p = try dialable(1, business: 9)
        let action = try XCTUnwrap(PayoutDial.dialAction(p))
        XCTAssertEqual(action.code, code(1))
        XCTAssertEqual(PayoutDial.url(action.url)?.absoluteString, "tel:*268*1*0599111001*50%23")
        XCTAssertTrue(PayoutDial.providerActions(p).isEmpty)  // never posted as a provider action
        XCTAssertNil(PayoutDial.dialAction(try payout(2, business: 9)))
    }

    func testTheDemoSendsNoURLSoNothingDials() throws {
        let action = try XCTUnwrap(PayoutDial.dialAction(try payout(1, business: 9, actions: "[\(dial(1, demo: true))]")))
        XCTAssertEqual(action.code, code(1))
        XCTAssertNil(PayoutDial.url(action.url))
        XCTAssertEqual(action.note, "الخدمة التجريبية: لا يُفتح الاتصال")
    }

    func testARawHashIsEscapedForTheDialer() {
        XCTAssertEqual(PayoutDial.url("tel:*268*1*0599111001*50#")?.absoluteString, "tel:*268*1*0599111001*50%23")
        XCTAssertNil(PayoutDial.url("intent://x"))
        XCTAssertNil(PayoutDial.url(nil))
    }

    func testGroupedByBusinessInTheServersOrder() throws {
        let rows = [try dialable(1, business: 9), try dialable(2, business: 4), try payout(3, business: 9), try dialable(4, business: 9)]
        let groups = PayoutDial.groups(rows)
        XCTAssertEqual(groups.map(\.business.id), [9, 4])
        XCTAssertEqual(groups[0].rows.map(\.id), [1, 3, 4])
        XCTAssertEqual(PayoutDial.queue(groups[0]), [1, 4])
        XCTAssertEqual(PayoutDial.queueButton(2), "حوّل لعمّالها واحدًا بعد الآخر (٢)")
        XCTAssertEqual(PayoutDial.progress(0, 2), "العامل ١ من ٢")
    }

    func testTheNextOneWaitsAndOneRecordedMeanwhileIsPassedOver() throws {
        let rows = [try dialable(1, business: 9), try payout(4, business: 9, status: "SENT"), try dialable(6, business: 9)]
        XCTAssertEqual(PayoutDial.next([1, 4, 6], from: 0, rows: rows), 0)
        XCTAssertEqual(PayoutDial.next([1, 4, 6], from: 1, rows: rows), 2)
        XCTAssertEqual(PayoutDial.next([1, 4, 6], from: 3, rows: rows), 3)
    }

    func testRecordedWithViaAndTheNumberMayBeLeftOut() throws {
        let body = try JSONEncoder().encode(ReferenceFeeRequest(reference: "", fee: 0, via: PayoutDial.via))
        let object = try XCTUnwrap(JSONSerialization.jsonObject(with: body) as? [String: Any])
        XCTAssertEqual(object["via"] as? String, "jawwal_ussd")
        let plain = try JSONEncoder().encode(ReferenceFeeRequest(reference: "TRX-1", fee: 0))
        XCTAssertFalse(String(decoding: plain, as: UTF8.self).contains("via"))
    }
}
