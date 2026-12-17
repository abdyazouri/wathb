import XCTest
@testable import Wathb

/// A display-only text the server leaves out, sends null or as another type reads "" (the screen opens); money, IDs,
/// states, flags, counts, lists and objects never get a default: the error names the key path, for every role.
final class TolerantDecodingTests: XCTestCase {
    struct Wage: Decodable { let id: String; let amount: Int; let status: String; let jobTitle: String; let amountDisplay: String }
    struct Screen: Decodable {
        let title: String
        let workerName: String
        let note: String?
        let wages: [Wage]
    }

    private let decoder: JSONDecoder = {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d
    }()

    private func decode<T: Decodable>(_ type: T.Type, _ json: String) throws -> (T, [String]) {
        try TolerantDecoding.decode(type, from: Data(json.utf8), using: decoder)
    }

    private let wage = #"{"id": "w-1", "amount": 5000, "status": "DUE", "job_title": "ف", "amount_display": "٥٠ ₪"}"#

    func testAStrictAnswerIsUntouchedAndNewFieldsIgnored() throws {
        let (s, repaired) = try decode(Screen.self, #"{"title": "ع", "worker_name": "س", "wages": [\#(wage)], "new": 1}"#)
        XCTAssertEqual(s.wages.first?.amount, 5000)
        XCTAssertEqual(repaired, [])
    }

    func testDisplayOnlyTextsReadEmpty() throws {
        let json = #"{"title": null, "wages": [{"id": "w-1", "amount": 5000, "status": "DUE", "job_title": 7, "amount_display": "٥٠ ₪"}]}"#
        let (s, repaired) = try decode(Screen.self, json)
        XCTAssertEqual(s.title, "")
        XCTAssertEqual(s.workerName, "")
        XCTAssertEqual(s.wages.first?.jobTitle, "")
        XCTAssertEqual(s.wages.first?.amount, 5000)
        XCTAssertEqual(Set(repaired), ["$.title", "$.workerName", "$.wages[0].jobTitle"])
    }

    func testMoneyIdsAndStatesNeverGetADefault() {
        for (json, path) in [
            (#"{"title": "ع", "worker_name": "س", "wages": [{"id": "w-1", "status": "DUE", "job_title": "ف", "amount_display": "x"}]}"#, "$.wages[0].amount"),
            (#"{"title": "ع", "worker_name": "س", "wages": [{"id": "w-1", "amount": "٥٠", "status": "DUE", "job_title": "ف", "amount_display": "x"}]}"#, "$.wages[0].amount"),
            (#"{"title": "ع", "worker_name": "س", "wages": [{"amount": 5000, "status": "DUE", "job_title": "ف", "amount_display": "x"}]}"#, "$.wages[0].id"),
            (#"{"title": "ع", "worker_name": "س", "wages": [{"id": "w-1", "amount": 5000, "status": null, "job_title": "ف", "amount_display": "x"}]}"#, "$.wages[0].status"),
            (#"{"title": "ع", "worker_name": "س"}"#, "$.wages"),
            // A shown amount is money too: never an empty wage.
            (#"{"title": "ع", "worker_name": "س", "wages": [{"id": "w-1", "amount": 5000, "status": "DUE", "job_title": "ف"}]}"#, "$.wages[0].amountDisplay"),
        ] {
            XCTAssertThrowsError(try decode(Screen.self, json)) { error in
                XCTAssertEqual((error as? TolerantDecoding.Failure)?.path, path, json)
            }
        }
    }

    func testDeadlinesAreNotDisplayOnly() {
        XCTAssertFalse(DisplayOnly.allows("deadline"))
        XCTAssertFalse(DisplayOnly.allows("replacementDeadline"))
        XCTAssertTrue(DisplayOnly.allows("statusDisplay"))
        XCTAssertFalse(DisplayOnly.allows("amountDisplay"))
    }

    func testThePathForAdminsAndDebugACodeForEveryoneElse() {
        let detail = "wages/: حقل ناقص: $.results[0].amount"
        let message = "ردّ غير متوقع من الخادم."
        XCTAssertEqual(APIError.text(message, detail: detail, role: "ADMIN", debug: false), "\(message)\n\(detail)")
        XCTAssertEqual(APIError.text(message, detail: detail, role: "WORKER", debug: true), "\(message)\n\(detail)")
        let worker = APIError.text(message, detail: detail, role: "WORKER", debug: false)
        XCTAssertEqual(worker, "\(message)\nرمز الخطأ: \(APIError.code(detail))")
        XCTAssertFalse(worker.contains("$.results"))
        XCTAssertEqual(APIError.code(detail), APIError.code(detail))  // stable: a code a user sends matches the log
        XCTAssertNotEqual(APIError.code(detail), APIError.code("wages/: حقل ناقص: $.results[0].id"))
        XCTAssertTrue(APIError.code(detail).hasPrefix("I-"))
        XCTAssertEqual(APIError.text(message, detail: nil, role: "BUSINESS", debug: false), message)
    }

    func testTheOldSmsBugWouldNowNameItsField() {
        struct Codes: Decodable { let lastHour: Int; let last24h: Int }
        XCTAssertThrowsError(try decode(Codes.self, #"{"last_hour": 1, "last_24h": 3}"#)) { error in
            XCTAssertEqual((error as? TolerantDecoding.Failure)?.path, "$.last24h")  // a count: never a silent 0
        }
    }
}
