import XCTest
@testable import Wathb

/// The placement models (the view models) against a fake client: what they load, call and say.
@MainActor
final class PlacementModelsViewModelTests: XCTestCase {
    private typealias F = PlacementFixtures

    override func setUp() { super.setUp(); AppRules.apply(F.rulesOn); PlacementsState.shared.set(nil) }
    override func tearDown() { AppRules.apply(nil); PlacementsState.shared.set(nil); super.tearDown() }

    func testTheWorkersListSetsTheGateAndApplyReloadsAndReports() async throws {
        let client = FakePlacementsClient()
        client.placementsList = [F.placement(1)]
        client.onApply = { id, note in client.placementsList = [F.placement(1, application: F.application())]; return F.application() }
        let model = WorkerPlacementsModel(client: client)
        await model.load()
        XCTAssertFalse(model.loading)
        XCTAssertEqual(model.placements.count, 1)
        XCTAssertEqual(PlacementsState.shared.workerHasSomething, true)
        XCTAssertEqual(model.open.map(\.id), [1])
        XCTAssertTrue(model.pending.isEmpty)

        model.apply(F.placement(1), coverNote: "أرغب")
        try await waitUntil { !model.busy && model.toast != nil }
        XCTAssertTrue(client.calls.contains("apply:1:أرغب"))
        XCTAssertEqual(model.toast, "أُرسل طلبك لفرصة العمل الممتدة")
        XCTAssertEqual(model.placements.first?.myApplication?.status, "PENDING")
        XCTAssertEqual(model.pending.map(\.id), [1])
    }

    func testAWorkerWithNothingOnTheListsHasNoEntryPoint() async {
        let model = WorkerPlacementsModel(client: FakePlacementsClient())
        await model.load()
        XCTAssertTrue(model.placements.isEmpty)
        XCTAssertEqual(PlacementsState.shared.workerHasSomething, false)
    }

    func testNothingIsCalledWhilePlacementsAreOff() async {
        AppRules.apply(F.rulesOff)
        let client = FakePlacementsClient()
        client.placementsList = [F.placement(1)]
        let model = WorkerPlacementsModel(client: client)
        await model.load()
        XCTAssertTrue(client.calls.isEmpty)
        XCTAssertTrue(model.placements.isEmpty)
        XCTAssertFalse(model.loading)
        let host = HostPlacementsModel(client: client)
        await host.load(); await host.loadPeriodPays()
        XCTAssertTrue(client.calls.isEmpty)
    }

    func testTheSeatLoadsItsDaysAbsencesAndPeriodPaysAndConfirmsThePeriodOnce() async throws {
        let client = FakePlacementsClient()
        client.seatById[21] = F.seat(21, days: [F.day("2027-01-03", "a1", "RECORDED"), F.day("2027-01-04", "a2", "ABSENT")])
        client.absencesById[21] = SeatAbsences(seatId: 21, status: "ACTIVE", unexcusedStreak: ["2027-01-04"])
        client.periodPayList = [F.periodPay(status: "AWAITING_ACK")]
        client.onConfirm = { id, password in client.periodPayList = [F.periodPay(status: "VERIFIED")]; return F.periodPay(status: "VERIFIED") }
        let model = SeatModel(client: client)
        await model.load(21)
        XCTAssertEqual(model.days.count, 2)
        XCTAssertEqual(model.absences?.unexcusedStreak, ["2027-01-04"])
        XCTAssertTrue(model.periodPays.first!.awaitsWorker)

        model.confirmPeriod(21, pay: 31, password: "secret")
        try await waitUntil { !model.busy && model.toast != nil }
        XCTAssertEqual(client.calls.filter { $0.hasPrefix("confirm") }, ["confirm:31:secret"])
        XCTAssertEqual(model.periodPays.first?.status, "VERIFIED")
    }

    func testAServerRefusalReachesTheScreenAsTheServersArabic() async throws {
        let client = FakePlacementsClient()
        client.seatById[21] = F.seat(21)
        client.absencesById[21] = SeatAbsences(seatId: 21, status: "ACTIVE")
        client.periodPayList = [F.periodPay(status: "DUE")]
        client.onReport = { _, _, _ in throw APIError(message: "لا يمكن الإبلاغ قبل إعلان الدفع.", status: 400) }
        let model = SeatModel(client: client)
        await model.load(21)
        do {
            try await model.reportPeriod(21, pay: 31, category: "PAYMENT_NOT_RECEIVED", description: "")
            XCTFail("expected the server's refusal")
        } catch {
            XCTAssertEqual(error.localizedDescription, "لا يمكن الإبلاغ قبل إعلان الدفع.")
        }
    }

    func testASeatThatCannotBeLoadedShowsTheMessage() async {
        let model = SeatModel(client: FakePlacementsClient())
        await model.load(99)
        XCTAssertNil(model.seat)
        XCTAssertEqual(model.error, "المقعد غير موجود.")
    }

    func testTheHostOffersASeatToAnApplicantAndThePlacementReloads() async throws {
        let client = FakePlacementsClient()
        client.placementById[1] = F.placement(1)
        client.applicationsById[1] = [F.application(11, status: "PENDING")]
        client.onOffer = { p, a in
            client.applicationsById[p] = [F.application(a, status: "OFFERED")]
            client.seatsList = [F.seat(21, status: "OFFERED")]
            var placement = F.placement(p); placement.seatsHeld = 1; client.placementById[p] = placement
            return F.application(a, status: "OFFERED")
        }
        let model = HostPlacementModel(client: client)
        await model.load(1)
        XCTAssertEqual(model.applications.first?.status, "PENDING")
        model.offer(1, 11)
        try await waitUntil { !model.busy && model.toast != nil }
        XCTAssertEqual(client.calls.filter { $0.hasPrefix("offer") }, ["offer:1:11"])
        XCTAssertEqual(model.applications.first?.status, "OFFERED")
        XCTAssertEqual(model.seats.count, 1)
        XCTAssertEqual(model.placement?.seatsHeld, 1)
    }

    func testTheHostsPeriodPaysListTheOnesToTransferFirst() async {
        let client = FakePlacementsClient()
        client.periodPayList = [F.periodPay(1, status: "OPEN"), F.periodPay(2, status: "LATE", effectiveDue: "2027-01-03"),
                                F.periodPay(3, status: "DUE", effectiveDue: "2027-02-03"), F.periodPay(4, status: "VERIFIED")]
        let model = HostPlacementsModel(client: client)
        await model.loadPeriodPays()
        XCTAssertEqual(model.periodPays.map(\.id), [2, 3, 1, 4])
    }

    func testTheAdminSettlesADisputedPeriodThroughThePeriodEndpoint() async throws {
        let client = FakePlacementsClient()
        client.periodPayById[31] = F.periodPay(31, status: "DISPUTED")
        client.onSettle = { id, action, notes in F.periodPay(id, status: "VERIFIED") }
        let model = PeriodPayModel(client: client)
        await model.load(31)
        try await model.settle(31, action: "verify", notes: "اتصلت بالعامل")
        XCTAssertTrue(client.calls.contains("settle:31:verify:اتصلت بالعامل"))
        XCTAssertEqual(model.pay?.status, "VERIFIED")
        XCTAssertEqual(model.toast, "تم تحديث النزاع بنجاح")
    }

    func testTheQualificationLoadsAndAConsentIsRecordedByKind() async throws {
        let client = FakePlacementsClient()
        var q = Qualification(); q.educationLevel = "DIPLOMA"; q.documentsEnabled = false
        q.consents = ["CANDIDATE_VISIBILITY": ConsentState(given: false, text: "نص")]
        client.qualificationValue = q
        client.onConsent = { kind, given in var r = q; r.consents = [kind: ConsentState(given: given, text: "نص")]; return r }
        let model = QualificationModel(client: client)
        await model.load()
        XCTAssertEqual(model.qualification?.educationLevel, "DIPLOMA")
        XCTAssertFalse(model.qualification!.uploadsEnabled)
        try await model.consent("CANDIDATE_VISIBILITY", given: true)
        XCTAssertEqual(client.calls.filter { $0.hasPrefix("consent") }, ["consent:CANDIDATE_VISIBILITY:true"])
        XCTAssertTrue(model.qualification!.consents!["CANDIDATE_VISIBILITY"]!.isGiven)
    }

    /// Waits for a Task started by the model (one action at a time) to finish.
    private func waitUntil(_ done: @escaping @MainActor () -> Bool, timeout: Double = 2) async throws {
        let start = Date()
        while !done() {
            if Date().timeIntervalSince(start) > timeout { XCTFail("timed out"); return }
            try await Task.sleep(for: .milliseconds(10))
        }
    }
}
