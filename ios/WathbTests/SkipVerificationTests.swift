import XCTest
@testable import Wathb

/// «المتابعة دون تأكيد الرقم»: never when the server requires a confirmed number; otherwise after a failed send or
/// two minutes.
final class SkipVerificationTests: XCTestCase {
    func testNeverWhenRequired() {
        XCTAssertFalse(SkipVerification.allowed(required: true, sendFailed: true, elapsed: 600))
    }

    func testNotBeforeAFailureOrTwoMinutes() {
        XCTAssertFalse(SkipVerification.allowed(required: false, sendFailed: false, elapsed: 0))
        XCTAssertFalse(SkipVerification.allowed(required: false, sendFailed: false, elapsed: 119))
    }

    func testAfterAFailedSend() {
        XCTAssertTrue(SkipVerification.allowed(required: false, sendFailed: true, elapsed: 1))
    }

    func testAfterTwoMinutes() {
        XCTAssertTrue(SkipVerification.allowed(required: false, sendFailed: false, elapsed: 120))
    }
}
