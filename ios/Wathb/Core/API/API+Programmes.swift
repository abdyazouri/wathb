import Foundation

/// «المؤسسات والبرامج»: the admin programme API (docs/PROGRAMMES.md). A one-time link returned here is shown
/// once and never kept.
extension API {
    private static var client: APIClient { .shared }

    // MARK: Institutions

    static func institutions() async throws -> [InstitutionRow] { try await client.get("admin/institutions/") }

    static func createInstitution(name: String, kind: String) async throws -> InstitutionRow {
        try await client.post("admin/institutions/", InstitutionCreateRequest(name: name, kind: kind))
    }

    static func institution(_ id: Int) async throws -> InstitutionDetail { try await client.get("admin/institutions/\(id)/") }

    static func createMember(institution: Int, _ r: MemberCreateRequest) async throws -> MemberLink {
        try await client.post("admin/institutions/\(institution)/members/", r)
    }

    static func newMemberLink(institution: Int, member: Int) async throws -> MemberLink {
        try await client.post("admin/institutions/\(institution)/members/\(member)/new-link/")
    }

    // MARK: Programmes

    static func programmes() async throws -> [ProgrammeInfo] { try await client.get("admin/programmes/") }

    static func programme(_ id: Int) async throws -> ProgrammeInfo { try await client.get("admin/programmes/\(id)/") }

    static func createProgramme(_ r: ProgrammeCreateRequest) async throws -> ProgrammeInfo {
        try await client.post("admin/programmes/", r)
    }

    static func updateProgramme(_ id: Int, _ r: ProgrammePatchRequest) async throws -> ProgrammeInfo {
        try await client.patch("admin/programmes/\(id)/", r)
    }

    /// Before the programme exists (step «المنشآت» of «برنامج جديد»).
    static func suggestedBusinesses(category: String, start: String, end: String) async throws -> [SuggestedBusiness] {
        try await client.get("admin/programmes/suggested-businesses/",
                             query: ["category": category, "start_date": start, "end_date": end])
    }

    static func suggestedBusinesses(programme: Int) async throws -> [SuggestedBusiness] {
        try await client.get("admin/programmes/\(programme)/suggested-businesses/")
    }

    static func addBusinesses(programme: Int, ids: [Int]) async throws -> [ProgrammeMembership] {
        try await client.post("admin/programmes/\(programme)/businesses/", BusinessIdsRequest(businessIds: ids))
    }

    /// «إلغاء البرنامج قبل بدايته»: any programme, before its start; returns the programme as cancelled.
    static func cancelProgrammeBeforeStart(_ id: Int, note: String) async throws -> ProgrammeInfo {
        try await client.post("admin/programmes/\(id)/cancel/", NoteRequest(note: note))
    }

    static func endParticipation(programme: Int, membership: Int) async throws -> ProgrammeMembership {
        try await client.post("admin/programmes/\(programme)/businesses/\(membership)/leave/", LeaveRequest(leftOn: nil))
    }

    /// The business agreed (how, in the note) that the institution sees its support wallet in the payments file.
    static func recordPayoutConsent(programme: Int, membership: Int, note: String) async throws -> ProgrammeMembership {
        try await client.post("admin/programmes/\(programme)/businesses/\(membership)/payout-consent/", NoteRequest(note: note))
    }

    static func withdrawPayoutConsent(programme: Int, membership: Int, note: String) async throws -> ProgrammeMembership {
        try await client.post("admin/programmes/\(programme)/businesses/\(membership)/payout-consent/withdraw/",
                              NoteRequest(note: note))
    }

    static func programmeSummary(_ id: Int) async throws -> ProgrammeSummary {
        try await client.get("admin/programmes/\(id)/summary/")
    }

    /// The demo service only (app config demo_mode).
    static func simulateWeek(programme: Int) async throws -> SimulatedWeek {
        try await client.post("admin/demo/simulate-week/", SimulateWeekRequest(programme: programme))
    }

    // MARK: Businesses

    static func setProgrammeProfile(business: Int, category: String, capacity: Int?, publicNameConsent: Bool,
                                    supportWallet: String, supportWalletProvider: String) async throws -> ProgrammeProfile {
        try await client.patch("admin/businesses/\(business)/programme-profile/",
                               ProgrammeProfileRequest(category: category, capacity: capacity,
                                                       publicNameConsent: publicNameConsent, supportWallet: supportWallet,
                                                       supportWalletProvider: supportWalletProvider))
    }
}
