import XCTest
@testable import Wathb

/// The admin's list of unreadable answers decodes, and a code is reported once per run.
final class AppErrorsTests: XCTestCase {
    func testTheRowDecodes() throws {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        let row = try d.decode(AppErrorRow.self, from: Data(#"{"id": 1, "code": "I-3F9A2C", "path": "wages/: حقل ناقص: $.amount", "endpoint": "wages/:id/payment/", "platform": "ios", "app_version": "1.2.0 (11)", "count": 3, "first_seen": "2026-12-17T10:00:00+00:00", "last_seen": "2026-12-17T11:00:00+00:00"}"#.utf8))
        XCTAssertEqual(row.code, "I-3F9A2C")
        XCTAssertEqual(row.count, 3)
    }

    func testOncePerCodePerRun() {
        let set = Locked<Set<String>>([])
        XCTAssertTrue(set.mutate { $0.insert("I-000001").inserted })
        XCTAssertFalse(set.mutate { $0.insert("I-000001").inserted })
    }
}
