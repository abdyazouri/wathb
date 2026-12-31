import Foundation

/// «فرص العمل الممتدة»: the placement endpoints (docs/API.md, android PlacementsApi.kt). Every path exists only while
/// the server's PLACEMENTS_ENABLED is on; the screens never call them while the rules say placements are off.
extension API {
    private static var client: APIClient { .shared }

    // MARK: Placements

    static func placements(programme: Int? = nil) async throws -> [Placement] {
        try await client.get("placements/placements/", query: programme.map { ["programme": String($0)] } ?? [:])
    }
    static func placement(_ id: Int) async throws -> Placement { try await client.get("placements/placements/\(id)/") }
    static func createPlacement(_ r: PlacementCreateRequest) async throws -> Placement { try await client.post("placements/placements/", r) }
    static func publishPlacement(_ id: Int) async throws -> Placement { try await client.post("placements/placements/\(id)/publish/") }
    static func cancelPlacement(_ id: Int, reason: String) async throws -> Placement {
        try await client.post("placements/placements/\(id)/cancel/", ReasonBody(reason: reason))
    }
    static func applyToPlacement(_ id: Int, coverNote: String) async throws -> PlacementApplication {
        try await client.post("placements/placements/\(id)/apply/", CoverNoteRequest(coverNote: coverNote))
    }
    static func placementApplications(_ id: Int) async throws -> [PlacementApplication] {
        try await client.get("placements/placements/\(id)/applications/")
    }
    static func offerSeat(placement: Int, application: Int) async throws -> PlacementApplication {
        try await client.post("placements/placements/\(placement)/applications/\(application)/offer/")
    }
    static func rejectApplication(placement: Int, application: Int) async throws -> PlacementApplication {
        try await client.post("placements/placements/\(placement)/applications/\(application)/reject/")
    }
    static func withdrawApplication(placement: Int, application: Int) async throws -> PlacementApplication {
        try await client.post("placements/placements/\(placement)/applications/\(application)/withdraw/")
    }
    static func placementSeats(_ id: Int) async throws -> [Seat] { try await client.get("placements/placements/\(id)/seats/") }

    // MARK: Seats

    static func seats() async throws -> [Seat] { try await client.get("placements/seats/") }
    static func seat(_ id: Int) async throws -> Seat { try await client.get("placements/seats/\(id)/") }
    static func acceptSeat(_ id: Int) async throws -> Seat { try await client.post("placements/seats/\(id)/accept/") }
    static func declineSeat(_ id: Int) async throws -> Seat { try await client.post("placements/seats/\(id)/decline/") }
    static func withdrawSeat(_ id: Int, reason: String) async throws -> Seat {
        try await client.post("placements/seats/\(id)/withdraw/", ReasonBody(reason: reason))
    }
    static func seatAbsences(_ id: Int) async throws -> SeatAbsences { try await client.get("placements/seats/\(id)/absences/") }
    static func excuseAbsence(_ absenceId: Int, kind: String, note: String) async throws -> Absence {
        try await client.post("placements/absences/\(absenceId)/excuse/", ExcuseRequest(kind: kind, note: note))
    }
    static func requestTermination(seat: Int, reason: String) async throws -> TerminationRequest {
        try await client.post("placements/seats/\(seat)/termination-requests/", ReasonBody(reason: reason))
    }

    // MARK: Period pays

    static func periodPays(seat: Int? = nil) async throws -> [PeriodPay] {
        try await client.get("placements/period-pays/", query: seat.map { ["seat": String($0)] } ?? [:])
    }
    static func periodPay(_ id: Int) async throws -> PeriodPay { try await client.get("placements/period-pays/\(id)/") }
    static func declarePeriod(_ id: Int, reference: String) async throws -> PeriodPay {
        try await client.post("placements/period-pays/\(id)/declare/", DeclarePeriodRequest(transactionReference: reference.trimmed))
    }
    /// `password` only when the phone could not run Face ID (as the per-day acknowledgement).
    static func confirmPeriod(_ id: Int, password: String?) async throws -> PeriodPay {
        try await client.post("placements/period-pays/\(id)/confirm/", ConfirmPeriodRequest(password: password))
    }
    static func reportPeriod(_ id: Int, category: String, description: String) async throws -> PeriodPay {
        try await client.post("placements/period-pays/\(id)/report/", ReportPeriodRequest(category: category, description: description.trimmed))
    }
    static func settlePeriod(_ id: Int, action: String, notes: String) async throws -> PeriodPay {
        try await client.post("placements/period-pays/\(id)/settle/", SettlePeriodRequest(action: action, reviewNotes: notes.trimmed))
    }
    static func requestExtension(_ id: Int, reasonKind: String, until: String, note: String) async throws -> ExtensionRequest {
        try await client.post("placements/period-pays/\(id)/extension/", ExtensionRequestBody(reasonKind: reasonKind, requestedUntil: until, note: note.trimmed))
    }

    // MARK: Qualification

    static func qualification() async throws -> Qualification { try await client.get("workers/qualification/") }
    static func updateQualification(_ r: QualificationUpdateRequest) async throws -> Qualification {
        try await client.patch("workers/qualification/", r)
    }
    static func consent(kind: String, given: Bool) async throws -> Qualification {
        try await client.post("workers/qualification/consents/", ConsentBody(kind: kind, given: given))
    }
}

/// The calls the placement models make, behind a protocol so the tests run them against a fake (android: the open
/// PlacementsRepository). The live one forwards to `API`.
protocol PlacementsClient: Sendable {
    func placements() async throws -> [Placement]
    func placement(_ id: Int) async throws -> Placement
    func createPlacement(_ r: PlacementCreateRequest) async throws -> Placement
    func publishPlacement(_ id: Int) async throws -> Placement
    func cancelPlacement(_ id: Int, reason: String) async throws -> Placement
    func apply(_ id: Int, coverNote: String) async throws -> PlacementApplication
    func applications(_ id: Int) async throws -> [PlacementApplication]
    func offer(placement: Int, application: Int) async throws -> PlacementApplication
    func reject(placement: Int, application: Int) async throws -> PlacementApplication
    func withdrawApplication(placement: Int, application: Int) async throws -> PlacementApplication
    func placementSeats(_ id: Int) async throws -> [Seat]
    func seats() async throws -> [Seat]
    func seat(_ id: Int) async throws -> Seat
    func acceptSeat(_ id: Int) async throws -> Seat
    func declineSeat(_ id: Int) async throws -> Seat
    func withdrawSeat(_ id: Int, reason: String) async throws -> Seat
    func seatAbsences(_ id: Int) async throws -> SeatAbsences
    func excuse(_ absenceId: Int, kind: String, note: String) async throws -> Absence
    func requestTermination(seat: Int, reason: String) async throws -> TerminationRequest
    func periodPays(seat: Int?) async throws -> [PeriodPay]
    func periodPay(_ id: Int) async throws -> PeriodPay
    func declarePeriod(_ id: Int, reference: String) async throws -> PeriodPay
    func confirmPeriod(_ id: Int, password: String?) async throws -> PeriodPay
    func reportPeriod(_ id: Int, category: String, description: String) async throws -> PeriodPay
    func settlePeriod(_ id: Int, action: String, notes: String) async throws -> PeriodPay
    func requestExtension(_ id: Int, reasonKind: String, until: String, note: String) async throws -> ExtensionRequest
    func qualification() async throws -> Qualification
    func updateQualification(_ r: QualificationUpdateRequest) async throws -> Qualification
    func consent(kind: String, given: Bool) async throws -> Qualification
}

struct LivePlacementsClient: PlacementsClient {
    func placements() async throws -> [Placement] { try await API.placements() }
    func placement(_ id: Int) async throws -> Placement { try await API.placement(id) }
    func createPlacement(_ r: PlacementCreateRequest) async throws -> Placement { try await API.createPlacement(r) }
    func publishPlacement(_ id: Int) async throws -> Placement { try await API.publishPlacement(id) }
    func cancelPlacement(_ id: Int, reason: String) async throws -> Placement { try await API.cancelPlacement(id, reason: reason) }
    func apply(_ id: Int, coverNote: String) async throws -> PlacementApplication { try await API.applyToPlacement(id, coverNote: coverNote) }
    func applications(_ id: Int) async throws -> [PlacementApplication] { try await API.placementApplications(id) }
    func offer(placement: Int, application: Int) async throws -> PlacementApplication { try await API.offerSeat(placement: placement, application: application) }
    func reject(placement: Int, application: Int) async throws -> PlacementApplication { try await API.rejectApplication(placement: placement, application: application) }
    func withdrawApplication(placement: Int, application: Int) async throws -> PlacementApplication { try await API.withdrawApplication(placement: placement, application: application) }
    func placementSeats(_ id: Int) async throws -> [Seat] { try await API.placementSeats(id) }
    func seats() async throws -> [Seat] { try await API.seats() }
    func seat(_ id: Int) async throws -> Seat { try await API.seat(id) }
    func acceptSeat(_ id: Int) async throws -> Seat { try await API.acceptSeat(id) }
    func declineSeat(_ id: Int) async throws -> Seat { try await API.declineSeat(id) }
    func withdrawSeat(_ id: Int, reason: String) async throws -> Seat { try await API.withdrawSeat(id, reason: reason) }
    func seatAbsences(_ id: Int) async throws -> SeatAbsences { try await API.seatAbsences(id) }
    func excuse(_ absenceId: Int, kind: String, note: String) async throws -> Absence { try await API.excuseAbsence(absenceId, kind: kind, note: note) }
    func requestTermination(seat: Int, reason: String) async throws -> TerminationRequest { try await API.requestTermination(seat: seat, reason: reason) }
    func periodPays(seat: Int?) async throws -> [PeriodPay] { try await API.periodPays(seat: seat) }
    func periodPay(_ id: Int) async throws -> PeriodPay { try await API.periodPay(id) }
    func declarePeriod(_ id: Int, reference: String) async throws -> PeriodPay { try await API.declarePeriod(id, reference: reference) }
    func confirmPeriod(_ id: Int, password: String?) async throws -> PeriodPay { try await API.confirmPeriod(id, password: password) }
    func reportPeriod(_ id: Int, category: String, description: String) async throws -> PeriodPay { try await API.reportPeriod(id, category: category, description: description) }
    func settlePeriod(_ id: Int, action: String, notes: String) async throws -> PeriodPay { try await API.settlePeriod(id, action: action, notes: notes) }
    func requestExtension(_ id: Int, reasonKind: String, until: String, note: String) async throws -> ExtensionRequest {
        try await API.requestExtension(id, reasonKind: reasonKind, until: until, note: note)
    }
    func qualification() async throws -> Qualification { try await API.qualification() }
    func updateQualification(_ r: QualificationUpdateRequest) async throws -> Qualification { try await API.updateQualification(r) }
    func consent(kind: String, given: Bool) async throws -> Qualification { try await API.consent(kind: kind, given: given) }
}
