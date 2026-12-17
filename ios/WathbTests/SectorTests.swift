import XCTest
@testable import Wathb

/// The opportunity's sector: the list comes from the server with the business's own as the default, and the form
/// leaves it out when the list could not be loaded (the server then takes the business's own).
final class SectorTests: XCTestCase {
    func testTheListAndItsDefaultComeFromTheServer() throws {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        let json = #"[{"value": "FOOD", "label": "مطاعم ومطابخ", "default": true}, {"value": "OTHER", "label": "أخرى", "default": false}]"#
        let list = try d.decode([Sector].self, from: Data(json.utf8))
        XCTAssertEqual(list.first { $0.default == true }?.value, "FOOD")
        XCTAssertEqual(list.map(\.label), ["مطاعم ومطابخ", "أخرى"])
    }

    func testTheSectorIsSentOnlyWhenChosen() throws {
        let e = JSONEncoder(); e.keyEncodingStrategy = .convertToSnakeCase
        func body(_ category: String?) throws -> [String: Any] {
            let r = JobCreateRequest(title: "ع", description: "و", locationAddress: "ع", locationCity: "غزة",
                                     workDate: "2026-12-18", startTime: "08:00", endTime: "14:00", numWorkersNeeded: 1,
                                     wageAmount: 5000, wageBasis: "PER_DAY", category: category)
            return try XCTUnwrap(JSONSerialization.jsonObject(with: e.encode(r)) as? [String: Any])
        }
        XCTAssertEqual(try body("FOOD")["category"] as? String, "FOOD")
        XCTAssertNil(try body(nil)["category"])
    }
}
