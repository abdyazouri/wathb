import XCTest
@testable import Wathb

/// «الرصيد المحجوز» in the app: the business's balance and request as the server sends them, when the screen shows,
/// the admin's payout lines, the wage that Wathb pays, and the times in Gaza.
final class ReserveTests: XCTestCase {
    private let decoder: JSONDecoder = {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d
    }()

    private func m(_ a: Int) -> String { #"{"amount": \#(a), "display": "\#(a / 100) ₪"}"# }

    private func seat(_ status: String, requested: Int) -> String {
        #"{"id": 4, "week_id": 2, "programme": {"id": 1, "name": "ب"}, "first_day": "2026-12-19","#
            + #" "last_day": "2026-12-24", "work_days": 6, "capacity": 2, "share": \#(m(36000)),"#
            + #" "requested": \#(m(requested)), "committed": \#(m(0)), "used": \#(m(0)), "status": "\#(status)","#
            + #" "status_display": "بانتظار التحويل", "deadline": "2026-12-16T16:00:00+00:00","#
            + #" "week_status": "REQUESTED", "replacement": false}"#
    }

    private func summary(show: Bool, free: Int, seats: [String]) -> String {
        #"{"enabled": \#(show), "show": \#(show), "merchant": {"wallet": "0599000777", "provider": "JAWWAL_PAY"},"#
            + #" "rules": {"refund_days": 3}, "texts": {"empty": "لا رصيد", "request_note": "إن لم يكتمل…","#
            + #" "refund_note": "خلال ٣ أيام"}, "accounts": ["#
            + #"{"id": 1, "programme": {"id": 1, "name": "ب"}, "business": {"id": 9, "name": "م"},"#
            + #" "free": \#(m(free)), "committed": \#(m(0)), "held": \#(m(0)), "total": \#(m(free)),"#
            + #" "seats": [\#(seats.joined(separator: ","))], "refunds": [], "entries": [],"#
            + #" "refund_confirm": "يعيد وَثْب \#(free / 100) ₪ خلال ٣ أيام."}]}"#
    }

    func testTheBusinessRequestDecodesWithNetting() throws {
        let s = try decoder.decode(ReserveSummary.self, from: Data(summary(show: true, free: 10000,
                                                                          seats: [seat("INVITED", requested: 26000)]).utf8))
        let account = try XCTUnwrap(s.accounts.first)
        XCTAssertEqual(account.openSeat?.stillToPay, 26000)  // share 360 ₪ − 100 ₪ free
        XCTAssertNil(account.openSeat?.business)
        XCTAssertEqual(s.merchant.wallet, "0599000777")
        XCTAssertTrue(s.visible)
    }

    func testTheServerDecidesTheScreenAndItsSentences() throws {
        let off = try decoder.decode(ReserveSummary.self, from: Data(summary(show: false, free: 0, seats: []).utf8))
        XCTAssertFalse(off.visible)  // hidden until the server says so: no app build when it is turned on
        let on = try decoder.decode(ReserveSummary.self, from: Data(summary(show: true, free: 500, seats: []).utf8))
        XCTAssertTrue(on.visible)
        XCTAssertEqual(on.text("refund_note"), "خلال ٣ أيام")
        XCTAssertEqual(on.text("missing"), "")
        XCTAssertEqual(on.accounts[0].refundConfirm, "يعيد وَثْب 5 ₪ خلال ٣ أيام.")
        let funded = try decoder.decode(ReserveSummary.self, from: Data(summary(show: true, free: 0,
                                                                               seats: [seat("FUNDED", requested: 0)]).utf8))
        XCTAssertNil(funded.accounts[0].openSeat)
    }

    func testThePayoutWaitingLines() throws {
        func payout(_ status: String, short: String = "", dispute: Bool? = nil) throws -> ReservePayout {
            let disputeField = dispute.map { #", "dispute_open": \#($0)"# } ?? ""
            let json = #"{"id": 1, "status": "\#(status)", "status_display": "x", "short_reason": "\#(short)","#
                + #" "work_date": "2026-12-19", "programme": {"id": 1, "name": "ب"}, "business": {"id": 9, "name": "م"},"#
                + #" "worker": {"id": "u-1", "name": "ع"}, "wage": \#(m(5000)), "business_share": \#(m(3000)),"#
                + #" "support_share": \#(m(2000)), "payee_wallet": "0599111222", "payee_provider": "JAWWAL_PAY","#
                + #" "payee_provider_name": "Jawwal Pay", "due_at": "2026-12-20T10:00:00.123+00:00", "overdue": false,"#
                + #" "wage_status": "DUE", "transfers": []\#(disputeField)}"#
            return try decoder.decode(ReservePayout.self, from: Data(json.utf8))
        }
        XCTAssertNil(try payout("QUEUED").waitingLine)
        XCTAssertEqual(try payout("SHORT", short: "business").waitingLine, "لا يكفيه رصيد المنشأة المحجوز بعد.")
        XCTAssertEqual(try payout("SHORT", short: "support").waitingLine, "لا يكفيه دعم البرنامج لهذا الأسبوع بعد.")
        XCTAssertTrue(try payout("HELD", dispute: true).waitingLine?.contains("اعتراض مفتوح") == true)
        XCTAssertTrue(try payout("HELD", dispute: false).waitingLine?.contains("قرّر") == true)
    }

    func testAWagePaidByWathbAndAnOlderServer() throws {
        let base = #""id": "w-1", "assignment": "a-1", "job_title": "ف", "worker_phone": null, "worker_name": "ع","#
            + #" "business_name": "م", "business_phone": null, "amount": 5000, "currency": "ILS","#
            + #" "amount_display": "50 ₪", "due_date": "2026-12-19", "status": "DUE", "declarations": []"#
        let wathb = try decoder.decode(WageObligation.self, from: Data(("{" + base
            + #", "paid_by_wathb": true, "payer_note": "يدفعه وَثْب"}"#).utf8))
        XCTAssertEqual(wathb.paidByWathb, true)
        XCTAssertEqual(wathb.payerNote, "يدفعه وَثْب")
        let older = try decoder.decode(WageObligation.self, from: Data(("{" + base + "}").utf8))
        XCTAssertNil(older.paidByWathb)
    }

    func testTimesAreShownInGazaAndAmountsAsTyped() {
        // 16:00 UTC on 16 December is 18:00 in Gaza (UTC+2 in winter).
        XCTAssertEqual(ReserveFormat.moment("2026-12-16T16:00:00+00:00"), "١٦ ديسمبر ٢٠٢٦، ٦:٠٠ مساءً")
        XCTAssertEqual(ReserveFormat.plain(26000), "260")
        XCTAssertEqual(ReserveFormat.plain(26050), "260.50")
    }
}
