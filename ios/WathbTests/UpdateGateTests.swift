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
            #"{"ios_min_supported_build": 11, "ios_app_store_url": "https://apps.apple.com/app/id1"}"#.utf8))
        XCTAssertEqual(config.iosMinSupportedBuild, 11)
        XCTAssertEqual(config.iosAppStoreUrl, "https://apps.apple.com/app/id1")
        XCTAssertNil(try d.decode(AppConfig.self, from: Data("{}".utf8)).iosMinSupportedBuild)
    }
}
