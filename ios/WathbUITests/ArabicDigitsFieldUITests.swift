import XCTest

/// The job form's number fields under fast typing: no keystroke may be lost while the digits turn Arabic-Indic.
final class ArabicDigitsFieldUITests: XCTestCase {
    private func formApp() -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-UITestJobForm", "-AppleLanguages", "(ar)", "-AppleLocale", "ar_PS"]
        app.launch()
        return app
    }

    /// The wage field: the last text field of the form.
    private func wage(_ app: XCUIApplication) -> XCUIElement {
        let fields = app.textFields
        XCTAssertTrue(fields.firstMatch.waitForExistence(timeout: 10))
        return fields.element(boundBy: fields.count - 1)
    }

    private func clear(_ field: XCUIElement) {
        let current = field.value as? String ?? ""
        if !current.isEmpty { field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: current.count)) }
    }

    func testFastTypingKeepsEveryDigit() {
        let app = formApp()
        let field = wage(app)
        field.tap()
        for (typed, shown) in [("45", "٤٥"), ("120", "١٢٠"), ("1500", "١٥٠٠")] {
            clear(field)
            field.typeText(typed)  // XCUITest types as fast as the app accepts
            XCTAssertEqual(field.value as? String, shown, "typed \(typed)")
        }
    }

    func testWorkersCountToo() {
        let app = formApp()
        let fields = app.textFields
        XCTAssertTrue(fields.firstMatch.waitForExistence(timeout: 10))
        let workers = fields.element(boundBy: fields.count - 2)
        workers.tap()
        clear(workers)
        workers.typeText("1500")
        XCTAssertEqual(workers.value as? String, "١٥٠٠")
    }
}
