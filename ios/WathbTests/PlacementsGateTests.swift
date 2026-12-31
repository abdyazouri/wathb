import XCTest
@testable import Wathb

/// The rule above all (docs/PLACEMENTS.md, section 14): on a server where placements are off, or for a user on no
/// placement programme, no placement entry point exists: every card, tab, menu item and form field stays hidden.
final class PlacementsGateTests: XCTestCase {
    override func tearDown() { AppRules.apply(nil); super.tearDown() }

    func testPlacementsOffInTheRulesResponseMeansNoEntryPoint() {
        let rules = PlacementFixtures.rulesOff
        XCTAssertNil(rules.placements)
        XCTAssertFalse(PlacementsGate.enabled(rules))
        // Even a worker who (somehow) has something to show sees nothing while the server says off.
        XCTAssertFalse(PlacementsGate.workerShows(rules, hasSomething: true))
        // No rules at all (offline at start): off.
        XCTAssertFalse(PlacementsGate.enabled(nil))
        XCTAssertFalse(PlacementsGate.workerShows(nil, hasSomething: true))
        // The default rules object the screens fall back to carries no lists: nothing to offer.
        XCTAssertTrue(PlacementsGate.rules(nil).options("excuse_kind").isEmpty)
        XCTAssertEqual(PlacementsGate.rules(nil).maxExtensionDays, 14)
        // The kept copy survives a round trip through UserDefaults without the key, as before.
        AppRules.apply(rules)
        XCTAssertFalse(PlacementsGate.enabled())
    }

    func testPlacementsOnButTheWorkerHasNothingStillHidesTheWorkerEntryPoints() {
        let rules = PlacementFixtures.rulesOn
        XCTAssertTrue(PlacementsGate.enabled(rules))
        XCTAssertFalse(PlacementsGate.workerShows(rules, hasSomething: false))
        XCTAssertFalse(PlacementsGate.workerShows(rules, hasSomething: nil))  // not checked yet: hidden
        XCTAssertTrue(PlacementsGate.workerShows(rules, hasSomething: true))
    }

    func testTheRulesPlacementsObjectIsParsedWithItsListsAndDefaults() throws {
        let p = PlacementsGate.rules(PlacementFixtures.rulesOn)
        XCTAssertEqual(p.options("extension_reason").map(\.0), ["BANK_DELAY", "TECHNICAL"])
        XCTAssertEqual(p.options("extension_reason").map(\.1), ["تأخر البنك", "عطل تقني"])
        XCTAssertEqual(p.label("pay_period", "MONTH"), "شهر")
        XCTAssertEqual(p.label("pay_period", "WEEK"), "WEEK")  // unknown value: shown as is
        XCTAssertEqual(p.maxExtensionDays, 14)
        XCTAssertEqual(p.defaultInt("pay_grace_days"), 3)
        XCTAssertEqual(p.defaultText("pay_period"), "MONTH")
        XCTAssertEqual(p.text("consent", "built in"), "نص")
        XCTAssertEqual(p.text("missing", "built in"), "built in")
        // Kept for the next launch and read back unchanged.
        AppRules.apply(PlacementFixtures.rulesOn)
        let data = try JSONEncoder().encode(AppRules.current)
        let back = try JSONDecoder().decode(AppRulesPayload.self, from: data)
        XCTAssertEqual(back.placements, PlacementFixtures.rulesOn.placements)
    }

    func testCheckWorkerNeverCallsTheServerWhilePlacementsAreOff() async {
        let client = FakePlacementsClient()
        client.placementsList = [PlacementFixtures.placement()]
        let off = await PlacementsGate.checkWorker(client, rules: PlacementFixtures.rulesOff)
        XCTAssertEqual(off, false)
        XCTAssertTrue(client.calls.isEmpty)

        let on = await PlacementsGate.checkWorker(client, rules: PlacementFixtures.rulesOn)
        XCTAssertEqual(on, true)
        XCTAssertEqual(client.calls, ["placements", "seats"])

        let empty = FakePlacementsClient()
        let nothing = await PlacementsGate.checkWorker(empty, rules: PlacementFixtures.rulesOn)
        XCTAssertEqual(nothing, false)
    }

    func testAnAssignmentIsAPlacementDayOnlyWithPlacementSeatId() {
        XCTAssertFalse(PlacementFixtures.assignment("a").isPlacementDay)
        XCTAssertTrue(PlacementFixtures.assignment("b", placementSeatId: 21).isPlacementDay)
        XCTAssertTrue(PlacementLogic.showsDailyWageActions(PlacementFixtures.assignment("a")))
        XCTAssertFalse(PlacementLogic.showsDailyWageActions(PlacementFixtures.assignment("b", placementSeatId: 21)))
        XCTAssertTrue(PlacementLogic.showsDailyWageActions(nil))
    }
}
