import XCTest
@testable import Wathb

/// «تسجيل تحويل»: the optional crypto route, as typed, as sent and as the server returns it.
final class TransferRouteTests: XCTestCase {
    func testTheCryptoAmountStaysTextAsStated() {
        XCTAssertEqual(TransferRoute.cryptoAmount("1250.500000"), "1250.500000")
        XCTAssertEqual(TransferRoute.cryptoAmount("١٬٢٥٠٫٥"), "1250.5")
        XCTAssertEqual(TransferRoute.cryptoAmount("1,250"), "1250")
        XCTAssertEqual(TransferRoute.cryptoAmount("  "), "")
        XCTAssertNil(TransferRoute.cryptoAmount("0"))
        XCTAssertNil(TransferRoute.cryptoAmount("1.2.3"))
        XCTAssertNil(TransferRoute.cryptoAmount("12."))
        XCTAssertNil(TransferRoute.cryptoAmount("1e3"))
        XCTAssertNil(TransferRoute.cryptoAmount("-5"))
    }

    func testOptionalShekels() {
        XCTAssertEqual(TransferRoute.agorot("٣٫٦٥"), .some(365))
        XCTAssertEqual(TransferRoute.agorot(""), .some(nil))
        XCTAssertNil(TransferRoute.agorot("abc") as Int??)
    }

    func testOnlyTheTypedFieldsAreSent() throws {
        var request = TransferCreateRequest(receivedOn: "2026-12-12", ilsReceived: 120_000, bankReference: "BOP-1",
                                            donationIds: nil, allInTransit: true)
        let encoder = JSONEncoder(); encoder.keyEncodingStrategy = .convertToSnakeCase
        let plain = try XCTUnwrap(JSONSerialization.jsonObject(with: encoder.encode(request)) as? [String: Any])
        XCTAssertEqual(Set(plain.keys), ["received_on", "ils_received", "bank_reference", "all_in_transit"])
        request.cryptoAsset = "USDT"
        request.cryptoAmount = "1250.5"
        request.brokerFeeAgorot = 450
        let sent = try JSONSerialization.jsonObject(with: encoder.encode(request)) as? [String: Any]
        XCTAssertEqual(sent?["crypto_amount"] as? String, "1250.5")
        XCTAssertEqual(sent?["broker_fee_agorot"] as? Int, 450)
        XCTAssertNil(sent?["broker_rate_agorot"])
    }

    func testDecodesWithAndWithoutTheRoute() throws {
        let decoder = JSONDecoder(); decoder.keyDecodingStrategy = .convertFromSnakeCase
        let old = #"{"id": 1, "received_on": "2026-12-07", "ils_received": {"amount": 120000, "display": "١٢٠٠ ₪"},"#
            + #" "bank_reference": "BOP-1", "donations_count": 5, "direct": false}"#
        let before = try decoder.decode(FundTransfer.self, from: Data(old.utf8))
        XCTAssertFalse(before.hasRoute)
        let new = #"{"id": 2, "received_on": "2026-12-12", "ils_received": {"amount": 100010, "display": "١٠٠٠٫١٠ ₪"},"#
            + #" "bank_reference": "BOP-2", "donations_count": 2, "direct": false, "currency": "USD","#
            + #" "crypto_transaction_id": "0xabc", "crypto_asset": "USDT", "crypto_amount": "1250.5","#
            + #" "broker_rate": {"amount": 365, "display": "٣٫٦٥ ₪"}, "broker_fee": null, "broker_receipt_reference": ""}"#
        let after = try decoder.decode(FundTransfer.self, from: Data(new.utf8))
        XCTAssertTrue(after.hasRoute)
        XCTAssertEqual(after.brokerRate?.amount, 365)
        XCTAssertNil(after.brokerFee)
        XCTAssertEqual(TransferRoute.cryptoText(after.cryptoAmount ?? "", asset: after.cryptoAsset ?? ""), "1250.5 USDT")
        XCTAssertEqual(TransferRoute.rateText("٣٫٦٥ ₪", currency: "USD"), "٣٫٦٥ ₪ لكل USD")
    }
}
