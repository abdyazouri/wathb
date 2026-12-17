import XCTest
@testable import Wathb

/// «محفظة استلام الأجر» (worker) and the frozen provider on «تحويل الأجر» (business).
final class WageWalletTests: XCTestCase {
    private let decoder: JSONDecoder = {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d
    }()
    private let payment = #"{"wage_id": "w", "mode": "manual", "status": "DUE", "payable": true, "amount": 8000,"#
        + #" "amount_display": "٨٠ ₪", "job_title": "t", "worker_name": "n", "worker_wallet": "+970569123987","#
        + #" "business_wallet": null, "needs_wallet": false, "attempt": null"#

    func testThePaymentScreenNamesTheFrozenProvider() throws {
        let info = try decoder.decode(PaymentInfo.self,
                                      from: Data((payment + #", "worker_wallet_provider_name": "PalPay"}"#).utf8))
        XCTAssertEqual(info.walletProviderName, "PalPay")
    }

    func testAnOlderServerMeansJawwalPay() throws {
        XCTAssertEqual(try decoder.decode(PaymentInfo.self, from: Data((payment + "}").utf8)).walletProviderName,
                       "Jawwal Pay")
        let blank = payment + #", "worker_wallet_provider_name": ""}"#
        XCTAssertEqual(try decoder.decode(PaymentInfo.self, from: Data(blank.utf8)).walletProviderName, "Jawwal Pay")
    }

    func testTheChoiceIsOffUnlessTheServerSaysSo() throws {
        let required = #""ios_min_supported_build": 0, "phone_verification_required": false"#
        let old = try decoder.decode(AppConfig.self, from: Data(#"{"support_whatsapp": "", \#(required)}"#.utf8))
        XCTAssertNil(old.wageWalletChoiceEnabled)
        let on = try decoder.decode(AppConfig.self, from: Data(#"{"wage_wallet_choice_enabled": true, \#(required)}"#.utf8))
        XCTAssertEqual(on.wageWalletChoiceEnabled, true)
    }

    func testAChangeSendsTheCodeOrThePasswordNeverBoth() throws {
        let encoder = JSONEncoder(); encoder.keyEncodingStrategy = .convertToSnakeCase
        let sms = WageWalletChange.make(provider: "PALPAY", useRegisteredPhone: false, typed: "٠٥٦٩١٢٣٩٨٧",
                                        verification: "sms", code: "١٢٣٤٥٦", password: "secret")
        let smsJSON = try XCTUnwrap(JSONSerialization.jsonObject(with: encoder.encode(sms)) as? [String: String])
        XCTAssertEqual(smsJSON, ["provider": "PALPAY", "wallet": "0569123987", "code": "123456"])
        let password = WageWalletChange.make(provider: "BANK_OF_PALESTINE", useRegisteredPhone: true, typed: "0569",
                                             verification: "password", password: "secret")
        let passwordJSON = try XCTUnwrap(JSONSerialization.jsonObject(with: encoder.encode(password)) as? [String: String])
        XCTAssertEqual(passwordJSON, ["provider": "BANK_OF_PALESTINE", "wallet": "", "current_password": "secret"])
        XCTAssertEqual(WageWalletChange.make(provider: "PALPAY", useRegisteredPhone: false, typed: " +970569123987 ",
                                             verification: "sms", code: "123456").wallet, "+970569123987")
    }

    func testOnlyAPalestinianMobileGoesToTheCodeStep() {
        for good in ["0599123456", "٠٥٦٩١٢٣٩٨٧", "+970599123456", "+972569123456", "00970599123456"] {
            XCTAssertTrue(WageWalletChange.isMobile(good), good)
        }
        for bad in ["", "059912345", "0581234567", "+15551234567", "abc"] {
            XCTAssertFalse(WageWalletChange.isMobile(bad), bad)
        }
    }

    func testTheProfileSummary() throws {
        let body = #"{"enabled": true, "provider": "PALPAY", "provider_name": "PalPay", "wallet": "+970569123987","#
            + #" "uses_registered_phone": false, "providers": [{"value": "JAWWAL_PAY", "name": "Jawwal Pay"}],"#
            + #" "verification": "sms"}"#
        let wallet = try decoder.decode(WageWallet.self, from: Data(body.utf8))
        XCTAssertEqual(wallet.summary, "PalPay: 0569123987")
    }

    func testDecodesAPayableAssignment() throws {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        let json = #"[{"assignment": "a-1", "job_title": "فرصة", "business": "منشأة", "work_date": "2026-12-12","#
            + #" "wage_status": null, "worker_wallet": "+970569123987", "worker_wallet_provider": "PALPAY","#
            + #" "worker_wallet_provider_name": "PalPay"}]"#
        let rows = try d.decode([PayableAssignment].self, from: Data(json.utf8))
        XCTAssertEqual(rows.first?.id, "a-1")
        XCTAssertNil(rows.first?.wageStatus)
    }
}
