import XCTest
@testable import Wathb

/// «إعدادات الصندوق»: the category deadline in hours and the estimated rate, as the server sends and takes them.
final class FundSettingsTests: XCTestCase {
    func testDecodesAndEncodesTheNewFields() throws {
        let json = #"{"fee_percent": 5, "fallback_hours": 12, "estimated_rate_agorot": 320, "check_weekday": 2,"#
            + #" "check_time": "18:00", "priority_after_checks": 3}"#
        let decoder = JSONDecoder(); decoder.keyDecodingStrategy = .convertFromSnakeCase
        let s = try decoder.decode(FundSettingsData.self, from: Data(json.utf8))
        XCTAssertEqual(s, FundSettingsData(feePercent: 5, fallbackHours: 12, estimatedRateAgorot: 320))
        let encoder = JSONEncoder(); encoder.keyEncodingStrategy = .convertToSnakeCase
        let sent = try JSONSerialization.jsonObject(with: encoder.encode(s)) as? [String: Int]
        XCTAssertEqual(sent, ["fee_percent": 5, "fallback_hours": 12, "estimated_rate_agorot": 320])
    }

    func testTheTypedRateBecomesAgorot() {
        XCTAssertEqual(FundSettingsView.agorot("٣٢٠"), 320)
        XCTAssertEqual(FundSettingsView.agorot("320"), 320)
        XCTAssertEqual(FundSettingsView.agorot(""), 0)
        XCTAssertEqual(FundSettingsView.agorot("٩٩٩٩٩٩٩"), 100_000)  // the server's limit
    }
}
