import XCTest
@testable import Wathb

/// «وَثْب يدفع عنكم» in the admin app: the payer in the programme form, and the balance as the server sends it.
final class WathbMoneyTests: XCTestCase {
    private let decoder: JSONDecoder = {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d
    }()

    func testThePayerIsSentOnlyWhenWathbPays() throws {
        let model = ProgrammeFormModel()
        XCTAssertEqual(model.payer, "INSTITUTION")
        model.payer = "WATHB"
        model.fundingPath = "FUND"
        XCTAssertEqual(model.payer, "INSTITUTION")  // a fund programme is never «وَثْب يدفع عنكم»
        let encoder = JSONEncoder(); encoder.keyEncodingStrategy = .convertToSnakeCase
        var request = ProgrammeCreateRequest(name: "ب", institution: 1, fundingPath: "INSTITUTION_DIRECT", category: "FOOD",
                                             startDate: "2026-12-20", endDate: "2027-01-20", referenceDailyWage: 5000,
                                             supportPerDay: 2500, operatingDaysPerWeek: 6, supportBudget: 100_000)
        let plain = try XCTUnwrap(JSONSerialization.jsonObject(with: encoder.encode(request)) as? [String: Any])
        XCTAssertNil(plain["payer"])
        request.payer = "WATHB"
        let sent = try XCTUnwrap(JSONSerialization.jsonObject(with: encoder.encode(request)) as? [String: Any])
        XCTAssertEqual(sent["payer"] as? String, "WATHB")
    }

    func testDecodesTheBalanceAndItsNotice() throws {
        func m(_ a: Int) -> String { #"{"amount": \#(a), "display": "\#(a / 100) ₪"}"# }
        let balance = #"{"budget": \#(m(20000)), "incoming": \#(m(20000)), "paid": \#(m(5000)), "returned": \#(m(0)),"#
            + #" "carried_out": \#(m(0)), "held": \#(m(15000)), "open_days": \#(m(0)), "held_for_disputes": \#(m(0)),"#
            + #" "returnable": \#(m(15000)), "spend_cap": \#(m(20000)), "kept_for_next": \#(m(0)),"#
            + #" "funded_on": "2026-11-20", "cancelled_on": null, "last_day": "2026-12-01", "closes_on": "2026-12-08","#
            + #" "return_deadline": "2026-12-15", "return_due": true, "overdue": false, "keep_for_next": null,"#
            + #" "fee_line": "رسوم وَثْب بفاتورة منفصلة، ولا تُخصم من هذا الرصيد."}"#
        let json = #"{"programme": {"id": 1, "name": "ب", "institution": "م"}, "balance": "# + balance
            + #", "entries": [{"id": 3, "kind": "INCOMING", "kind_display": "تحويل من المؤسسة", "amount": \#(m(20000)),"#
            + #" "on_date": "2026-11-19", "reference": "BANK-1", "note": "", "other_programme": null, "recorded_at": "x","#
            + #" "voided": false, "voided_at": null, "void_reason": ""}], "payments": []}"#
        let money = try decoder.decode(WathbMoney.self, from: Data(json.utf8))
        XCTAssertEqual(money.balance.returnable.amount, 15000)
        XCTAssertEqual(money.entries.first?.kind, "INCOMING")
        XCTAssertTrue(money.notice?.contains("أعِد") ?? false)
    }

    func testAnOlderServerHasNoPayer() throws {
        let json = #"{"id": 1, "name": "ب", "institution": {"id": 1, "name": "م", "kind": "NGO", "kind_display": "ج"},"#
            + #" "funding_path": "INSTITUTION_DIRECT", "funding_path_display": "x", "category": "FOOD","#
            + #" "category_display": "x", "start_date": "2026-12-20", "end_date": "2027-01-20", "stage": "BEFORE_START","#
            + #" "reference_daily_wage": {"amount": 5000, "display": "x"}, "support_per_day": {"amount": 2500, "display": "x"},"#
            + #" "operating_days_per_week": 6, "support_budget": {"amount": 1, "display": "x"}, "eligibility": "OPEN","#
            + #" "eligibility_display": "x", "share_payment_method": "x", "businesses": null}"#
        let p = try decoder.decode(ProgrammeInfo.self, from: Data(json.utf8))
        XCTAssertFalse(p.wathbPays)
        XCTAssertNil(p.canCancel)
        XCTAssertFalse(p.showsCancel)  // an older server never shows «إلغاء البرنامج قبل بدايته»
        XCTAssertFalse(p.isCancelled)
    }

    func testCanCancelAndACancelledProgramme() throws {
        func programme(_ extra: String) -> String {
            #"{"id": 1, "name": "ب", "institution": {"id": 1, "name": "م", "kind": "WATHB_FUND", "kind_display": "ج"},"#
                + #" "funding_path": "FUND", "funding_path_display": "x", "category": "FOOD","#
                + #" "category_display": "x", "start_date": "2026-12-20", "end_date": "2027-01-20","#
                + #" "reference_daily_wage": {"amount": 5000, "display": "x"}, "support_per_day": {"amount": 2500, "display": "x"},"#
                + #" "operating_days_per_week": 6, "support_budget": {"amount": 1, "display": "x"}, "eligibility": "OPEN","#
                + #" "eligibility_display": "x", "share_payment_method": "x", "businesses": null, "# + extra + "}"
        }
        let open = try decoder.decode(ProgrammeInfo.self, from: Data(programme(
            #""stage": "BEFORE_START", "cancelled_on": null, "can_cancel": true"#).utf8))
        XCTAssertTrue(open.showsCancel)
        XCTAssertFalse(open.isCancelled)
        let cancelled = try decoder.decode(ProgrammeInfo.self, from: Data(programme(
            #""stage": "CANCELLED", "stage_display": "أُلغي", "cancelled_on": "2026-12-18", "can_cancel": false"#).utf8))
        XCTAssertFalse(cancelled.showsCancel)
        XCTAssertTrue(cancelled.isCancelled)
        XCTAssertEqual(ProgrammeLabels.stage("CANCELLED"), "أُلغي")
    }
}
