import XCTest
@testable import Wathb

/// The numbers and dates of the placement screens after the first hand run: amounts, references, Gaza dates.
final class PlacementFormatTests: XCTestCase {
    private let nbsp = "\u{00A0}"

    // the separators are the plain comma and point: the app's font has no glyph for «٬» or «٫», and the fallback drew
    // «٢ ,٠١٥» with a gap; between Arabic-Indic digits the comma sits tight and keeps the number in one run
    func testAmountsCarryTheThousandsSeparatorNoStraySpaceAndNoFractionWhenWhole() {
        XCTAssertEqual(112000.shekels, "١,١٢٠\(nbsp)₪")
        XCTAssertEqual(201500.shekels, "٢,٠١٥\(nbsp)₪")
        XCTAssertEqual(8000.shekels, "٨٠\(nbsp)₪")
        XCTAssertEqual(125050.shekels, "١,٢٥٠.٥٠\(nbsp)₪")
        XCTAssertEqual(123456700.shekels, "١,٢٣٤,٥٦٧\(nbsp)₪")
        XCTAssertEqual(0.shekels, "٠\(nbsp)₪")
        XCTAssertEqual((-4999).shekels, "-٤٩.٩٩\(nbsp)₪")
        XCTAssertFalse(201500.shekels.contains(" "))  // no space inside the number
        XCTAssertFalse(201500.shekels.contains("\u{066C}"))
    }

    func testTheMonthlyEstimateIsAWholeNumberOfShekelsOnOneLine() {
        XCTAssertEqual(173333.wholeShekels, "١,٧٣٣\(nbsp)₪")  // 1733.33 → 1733
        XCTAssertEqual(86667.wholeShekels, "٨٦٧\(nbsp)₪")     // 866.67 → 867
        XCTAssertEqual("تقدير شهري للاطلاع: \(173333.wholeShekels)", "تقدير شهري للاطلاع: ١,٧٣٣\(nbsp)₪")
    }

    func testATransactionReferenceIsShownExactlyAsTypedIsolatedAndLeftToRight() {
        XCTAssertEqual("TEST-1001".ltrIsolated, "\u{2066}TEST-1001\u{2069}")
        XCTAssertEqual("".ltrIsolated, "")
        let sentence = "سُجِّل الدفع برقم العملية \("TEST-1001".ltrIsolated)."
        XCTAssertTrue(sentence.contains("TEST-1001"))  // Latin digits kept
        XCTAssertFalse(sentence.contains("١٠٠١"))
        XCTAssertEqual("•••• 1234".ltrIsolated, "\u{2066}•••• 1234\u{2069}")
    }

    func testADatetimeIsReadAsItsGazaDateNeverTheUTCDate() {
        XCTAssertEqual(ArabicFormat.gazaDate("2026-12-31T22:37:00Z"), "2027-01-01")        // 00:37 Gaza on 1 January
        XCTAssertEqual(ArabicFormat.gazaDate("2027-01-01T00:37:00+02:00"), "2027-01-01")   // the server's own Gaza writing
        XCTAssertEqual(ArabicFormat.gazaDate("2026-12-31T21:30:00Z"), "2026-12-31")        // 23:30 Gaza, still the 31st
        XCTAssertEqual(ArabicFormat.gazaDate("2027-01-01"), "2027-01-01")                  // a plain date is kept
        XCTAssertEqual(ArabicFormat.gazaDate("2027-01-01T00:30:00"), "2027-01-01")         // no offset: its own date
        XCTAssertEqual(ArabicFormat.date("2026-12-31T22:37:00Z"), "١ يناير ٢٠٢٧")
        XCTAssertEqual(ArabicFormat.dayMonth("2027-01-03"), "٣ يناير")
    }
}
