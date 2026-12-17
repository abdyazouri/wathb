import XCTest
@testable import Wathb

/// A missing, null, mistyped or new field never breaks a whole screen; what cannot be read is reported with its key
/// path, shown to admins under the message.
final class TolerantDecodingTests: XCTestCase {
    struct Inner: Decodable, Equatable { let name: String; let count: Int }
    struct Screen: Decodable {
        let title: String
        let total: Int
        let ok: Bool
        let items: [Inner]
        let inner: Inner
        let note: String?
    }

    private let decoder: JSONDecoder = {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d
    }()

    private func decode(_ json: String) throws -> (Screen, [String]) {
        try TolerantDecoding.decode(Screen.self, from: Data(json.utf8), using: decoder)
    }

    func testAStrictAnswerIsUntouched() throws {
        let (s, repaired) = try decode(#"{"title": "ع", "total": 2, "ok": true, "items": [], "inner": {"name": "x", "count": 1}, "note": null, "new_field": 5}"#)
        XCTAssertEqual(s.title, "ع"); XCTAssertEqual(s.total, 2); XCTAssertEqual(s.inner.count, 1)
        XCTAssertEqual(repaired, [])  // a new field is simply ignored
    }

    func testMissingNullAndMistypedFieldsGetDefaults() throws {
        let (s, repaired) = try decode(#"{"title": null, "total": "٣", "items": [{"name": "a"}], "inner": null}"#)
        XCTAssertEqual(s.title, "")
        XCTAssertEqual(s.total, 0)
        XCTAssertFalse(s.ok)
        XCTAssertEqual(s.items, [Inner(name: "a", count: 0)])
        XCTAssertEqual(s.inner, Inner(name: "", count: 0))
        XCTAssertNil(s.note)
        XCTAssertTrue(repaired.contains("$.items[0].count"), "\(repaired)")
    }

    func testWhatCannotBeReadNamesItsPathForAdminsOnly() {
        XCTAssertThrowsError(try TolerantDecoding.decode([Inner].self, from: Data(#"{"a": 1}"#.utf8), using: decoder)) { error in
            XCTAssertNotNil(error as? TolerantDecoding.Failure)
        }
        XCTAssertEqual(APIError.text("ردّ غير متوقع من الخادم.", detail: "admin/sms/summary/: حقل ناقص: $.account", role: "ADMIN"),
                       "ردّ غير متوقع من الخادم.\nadmin/sms/summary/: حقل ناقص: $.account")
        XCTAssertEqual(APIError.text("ردّ غير متوقع من الخادم.", detail: "x", role: "WORKER"), "ردّ غير متوقع من الخادم.")
    }

    func testTheOldSmsScreenBugIsSurvivedEvenWithoutTheFix() throws {
        struct Codes: Decodable { let lastHour: Int; let last24h: Int }
        let (codes, repaired) = try TolerantDecoding.decode(Codes.self, from: Data(#"{"last_hour": 1, "last_24h": 3}"#.utf8),
                                                            using: decoder)
        XCTAssertEqual(codes.lastHour, 1)  // the screen opens; the unreadable count reads 0 and is logged
        XCTAssertEqual(repaired, ["$.last24h"])
    }
}
