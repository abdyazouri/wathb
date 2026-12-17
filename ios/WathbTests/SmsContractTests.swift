import XCTest
@testable import Wathb

/// «الرسائل النصية»: the summary exactly as the server sends it (Fixtures/sms_summary.json, which the backend test
/// yawmiyati.tests.test_sms_contract keeps identical in shape to the server's answer) decodes with the app's decoder.
final class SmsContractTests: XCTestCase {
    func testTheServersSummaryDecodes() throws {
        let url = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "sms_summary", withExtension: "json"))
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        let summary = try d.decode(SmsSummary.self, from: Data(contentsOf: url))
        XCTAssertEqual(summary.phoneCodes?.last24h, 3)  // "last_24h": the key that broke the screen
        XCTAssertEqual(summary.phoneCodes?.dailyCap, 200)
        XCTAssertEqual(summary.last7Days.states.first?.count, 4)
        XCTAssertEqual(summary.account.webhookDisplay, "يعمل")
    }
}
