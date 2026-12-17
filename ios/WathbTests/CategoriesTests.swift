import XCTest
@testable import Wathb

/// The sectors come only from the server: none is written in the app; a stopped one keeps its name on old records.
final class CategoriesTests: XCTestCase {
    override func tearDown() { AppRules.apply(nil); super.tearDown() }

    func testNoSectorIsWrittenInTheApp() {
        AppRules.apply(nil)
        XCTAssertTrue(ProgrammeLabels.categories.isEmpty)
        XCTAssertEqual(ProgrammeLabels.category("FOOD"), "FOOD")
    }

    func testTheServersActiveListAndEveryName() throws {
        let json = #"{"version": 1, "labels": {"category": {"FOOD": "مطاعم ومطابخ", "RETAIL": "محلات وبيع"}},"#
            + #" "lists": {"category": [{"value": "FOOD", "label": "مطاعم ومطابخ"}]}, "texts": {}}"#
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        AppRules.apply(try d.decode(AppRulesPayload.self, from: Data(json.utf8)))
        XCTAssertEqual(ProgrammeLabels.categories.map(\.0), ["FOOD"])        // RETAIL is stopped: not offered
        XCTAssertEqual(ProgrammeLabels.category("RETAIL"), "محلات وبيع")      // but old records still show it
    }

    func testTheAdminRowDecodes() throws {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        let row = try d.decode(CategoryRow.self, from: Data(#"{"id": 7, "code": "REPAIRS", "name_ar": "صيانة", "name_en": "Repairs", "keywords": "repair", "sort_order": 90, "active": false, "usage": {"jobs": 2}, "usage_display": "2 فرص عمل", "can_delete": false, "can_stop": true}"#.utf8))
        XCTAssertEqual(row.code, "REPAIRS"); XCTAssertFalse(row.active); XCTAssertFalse(row.canDelete)
    }
}
