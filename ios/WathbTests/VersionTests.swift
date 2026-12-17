import XCTest
@testable import Wathb

/// This build: 1.2.0 (11), the next build after 1.1.0 (10).
final class VersionTests: XCTestCase {
    func testTheVersionAndBuild() {
        let info = Bundle.main.infoDictionary ?? [:]
        XCTAssertEqual(info["CFBundleShortVersionString"] as? String, "1.2.0")
        XCTAssertEqual(info["CFBundleVersion"] as? String, "11")
    }
}
