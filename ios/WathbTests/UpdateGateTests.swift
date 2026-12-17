import XCTest
@testable import Wathb

/// The iPhone's forced update (app/config ios_min_supported_build).
final class UpdateGateTests: XCTestCase {
    func testOnlyALowerBuildIsBlocked() {
        XCTAssertFalse(UpdateGate.required(build: 10, minimum: nil))   // an older server
        XCTAssertFalse(UpdateGate.required(build: 10, minimum: 0))     // off
        XCTAssertFalse(UpdateGate.required(build: 10, minimum: 10))
        XCTAssertTrue(UpdateGate.required(build: 10, minimum: 11))
        XCTAssertFalse(UpdateGate.required(build: 12, minimum: 11))
    }

    func testDecodesTheConfig() throws {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        let config = try d.decode(AppConfig.self, from: Data(
            #"{"ios_min_supported_build": 11, "ios_app_store_url": "https://apps.apple.com/app/id1", "phone_verification_required": false}"#.utf8))
        XCTAssertEqual(config.iosMinSupportedBuild, 11)
        XCTAssertEqual(config.iosAppStoreUrl, "https://apps.apple.com/app/id1")
    }

    /// Required: a config without the minimum build (or the verification flag) is an error, never "no forced update".
    func testAMissingMinimumIsAnErrorNotOff() {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        XCTAssertThrowsError(try TolerantDecoding.decode(AppConfig.self, from: Data(#"{"phone_verification_required": true}"#.utf8), using: d))
        XCTAssertThrowsError(try TolerantDecoding.decode(AppConfig.self, from: Data(#"{"ios_min_supported_build": 0}"#.utf8), using: d))
    }
}
