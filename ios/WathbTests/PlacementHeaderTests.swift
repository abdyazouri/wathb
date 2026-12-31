import XCTest
@testable import Wathb

/// Every request carries `X-Wathb-Placements: 1` (docs/PLACEMENTS_ISOLATION.md): the lists may include placement items.
final class PlacementHeaderTests: XCTestCase {
    func testThePlacementsHeaderIsOnEveryRequestWithTheValueOne() {
        XCTAssertEqual(APIClient.placementsHeader, "X-Wathb-Placements")
        for path in ["assignments/", "app/rules/", "wages/", "placements/seats/"] {
            var request = URLRequest(url: APIClient.baseURL.appendingPathComponent(path))
            APIClient.addStandardHeaders(to: &request)
            XCTAssertEqual(request.value(forHTTPHeaderField: APIClient.placementsHeader), "1", path)
            XCTAssertEqual(request.value(forHTTPHeaderField: "Accept"), "application/json", path)
            XCTAssertEqual(request.value(forHTTPHeaderField: "Accept-Language"), "ar", path)
        }
    }
}
