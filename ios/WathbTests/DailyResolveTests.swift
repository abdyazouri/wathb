import XCTest
@testable import Wathb

/// «تم الحل» on a fund daily payment the business marked «لم يصلني».
final class DailyResolveTests: XCTestCase {
    private let decoder: JSONDecoder = {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d
    }()

    private func paid(_ extra: String) throws -> BusinessDayInfo.Paid {
        try decoder.decode(BusinessDayInfo.Paid.self,
                           from: Data((#"{"reference": "JP-1", "recorded_at": "2026-12-10T10:00:00+02:00""# + extra + "}").utf8))
    }

    func testOnlyAnOpenNotReceivedCanBeResolved() throws {
        XCTAssertFalse(try paid(#", "business_status": "NOT_RECEIVED""#).canResolve)  // an older server: no id
        XCTAssertTrue(try paid(#", "id": 4, "business_status": "NOT_RECEIVED", "admin_resolved_at": null"#).canResolve)
        XCTAssertFalse(try paid(#", "id": 4, "business_status": "PENDING""#).canResolve)
        let resolved = try paid(#", "id": 4, "business_status": "NOT_RECEIVED", "admin_resolved_at": "2026-12-11T09:00:00+02:00", "admin_resolution_notes": "وصل متأخرًا""#)
        XCTAssertFalse(resolved.canResolve)
        XCTAssertEqual(resolved.adminResolutionNotes, "وصل متأخرًا")
    }
}
