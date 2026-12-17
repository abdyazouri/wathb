import XCTest
@testable import Wathb

/// The business rules the app shows come from the server (app/rules/): its labels, lists and sentences win over the
/// built-in ones, which stay only for a first launch without a connection.
final class AppRulesTests: XCTestCase {
    override func tearDown() { AppRules.apply(nil); super.tearDown() }

    func testTheServersRulesWin() throws {
        let json = #"{"version": 1, "labels": {"job": {"PUBLISHED": "منشورة الآن", "NEW_STATE": "حالة جديدة"}, "category": {"FOOD": "مطاعم"}},"#
            + #" "lists": {"wage_basis": [{"value": "PER_DAY", "label": "باليوم"}], "category": [{"value": "FOOD", "label": "مطاعم"}]},"#
            + #" "texts": {"completion_request_worker": "خلال ١٢ ساعة"}}"#
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        AppRules.apply(try d.decode(AppRulesPayload.self, from: Data(json.utf8)))
        XCTAssertEqual(StatusLabels.label(StatusLabels.job, "PUBLISHED"), "منشورة الآن")
        XCTAssertEqual(StatusLabels.label(StatusLabels.job, "NEW_STATE"), "حالة جديدة")  // a status only the server knows
        XCTAssertEqual(StatusLabels.label(StatusLabels.job, "DRAFT"), "مسودة")  // not sent: the built-in one
        XCTAssertEqual(AppRules.options("wage_basis", []).map(\.1), ["باليوم"])
        XCTAssertEqual(ProgrammeLabels.category("FOOD"), "مطاعم")
        XCTAssertEqual(AppRules.text("completion_request_worker", "خلال ٢٤ ساعة"), "خلال ١٢ ساعة")
        XCTAssertEqual(ArabicFormat.basisWord("PER_DAY"), "يومي")
    }

    func testBuiltInWithoutTheServer() {
        AppRules.apply(nil)
        XCTAssertEqual(StatusLabels.label(StatusLabels.job, "PUBLISHED"), "منشور")
        XCTAssertEqual(AppRules.text("missing", "نص"), "نص")
        XCTAssertEqual(businessWageLabel("DUE"), "مستحق")
    }
}
