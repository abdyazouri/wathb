import XCTest
@testable import Wathb

/// The flags whose default would skip a step are required: consent, password change, phone verification and a block
/// are never read as false when the server leaves them out (backend test_required_flags_contract checks it sends them).
final class RequiredFlagsTests: XCTestCase {
    private let decoder: JSONDecoder = {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d
    }()

    func testTheUsersFlagsAreRequired() throws {
        let full = #"{"id": "u", "phone": "+970599", "role": "WORKER", "is_verified": true, "must_change_password": true, "consent_required": false, "phone_verified": true}"#
        let user = try decoder.decode(User.self, from: Data(full.utf8))
        XCTAssertTrue(user.mustChangePassword)
        for key in ["must_change_password", "consent_required", "phone_verified"] {
            let without = full.replacingOccurrences(of: #", "\#(key)": "#, with: #", "x_\#(key)": "#)
            XCTAssertThrowsError(try TolerantDecoding.decode(User.self, from: Data(without.utf8), using: decoder)) { error in
                XCTAssertTrue((error as? TolerantDecoding.Failure)?.path.hasPrefix("$.") == true, key)
            }
        }
    }

    func testABlockIsRequired() {
        XCTAssertThrowsError(try TolerantDecoding.decode(ReportResponse.self, from: Data(#"{"id": "r-1", "detail": "وصل"}"#.utf8),
                                                         using: decoder))
    }
}
