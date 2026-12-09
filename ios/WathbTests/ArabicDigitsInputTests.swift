import XCTest
@testable import Wathb

/// The digit mapping of the number fields: every digit the keyboard sends becomes Arabic-Indic, wherever it lands.
final class ArabicDigitsInputTests: XCTestCase {
    private func range(_ location: Int, _ length: Int = 0) -> NSRange { NSRange(location: location, length: length) }

    func testNormalise() {
        XCTAssertEqual(ArabicDigitsInput.normalise("45"), "٤٥")
        XCTAssertEqual(ArabicDigitsInput.normalise("۱۲۰"), "١٢٠")  // Persian digits
        XCTAssertEqual(ArabicDigitsInput.normalise("١٥٠٠"), "١٥٠٠")
        XCTAssertEqual(ArabicDigitsInput.normalise("4٥ab"), "٤٥ab")
    }

    func testTypingOneByOne() {
        var text = ""
        for key in ["1", "5", "0", "0"] {
            let result = ArabicDigitsInput.edit(text, range: range((text as NSString).length), replacement: key)
            text = result.text
            XCTAssertEqual(result.caret, (text as NSString).length)
        }
        XCTAssertEqual(text, "١٥٠٠")
        XCTAssertEqual(text.asciiDigits, "1500")
    }

    func testInsertInTheMiddleReplaceDeleteAndPaste() {
        XCTAssertEqual(ArabicDigitsInput.edit("١٢", range: range(1), replacement: "5").text, "١٥٢")
        XCTAssertEqual(ArabicDigitsInput.edit("١٢", range: range(1), replacement: "5").caret, 2)
        XCTAssertEqual(ArabicDigitsInput.edit("١٢٣", range: range(0, 3), replacement: "45").text, "٤٥")
        XCTAssertEqual(ArabicDigitsInput.edit("١٢٣", range: range(2, 1), replacement: "").text, "١٢")
        XCTAssertEqual(ArabicDigitsInput.edit("", range: range(0), replacement: "1500").text, "١٥٠٠")
    }

    func testAnOutOfRangeEditAppends() {
        XCTAssertEqual(ArabicDigitsInput.edit("١", range: range(5), replacement: "2").text, "١٢")
    }
}
