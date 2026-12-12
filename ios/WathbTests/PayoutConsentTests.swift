import XCTest
@testable import Wathb

/// A programme's business: the consent to show its support wallet in the institution's payments file.
final class PayoutConsentTests: XCTestCase {
    private let decoder: JSONDecoder = {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d
    }()
    private let membership = #"{"id": 3, "business_id": 9, "name": "منشأة", "joined_on": "2026-11-01", "left_on": null,"#
        + #" "weekly_cap": 12, "capacity": 2"#

    func testDecodesWithAndWithoutConsent() throws {
        let old = try decoder.decode(ProgrammeMembership.self, from: Data((membership + "}").utf8))
        XCTAssertNil(old.payoutWalletConsent)
        let none = try decoder.decode(ProgrammeMembership.self,
                                      from: Data((membership + #", "payout_wallet_consent": null}"#).utf8))
        XCTAssertNil(none.payoutWalletConsent)
        let given = membership + #", "payout_wallet_consent": {"at": "2026-12-12T10:00:00+02:00", "note": "بالتلفون"}}"#
        let consented = try decoder.decode(ProgrammeMembership.self, from: Data(given.utf8))
        XCTAssertEqual(consented.payoutWalletConsent?.note, "بالتلفون")
    }

    func testTheNoteIsSent() throws {
        let sent = try JSONSerialization.jsonObject(with: JSONEncoder().encode(NoteRequest(note: "وافق كتابيًا")))
        XCTAssertEqual(sent as? [String: String], ["note": "وافق كتابيًا"])
    }
}
