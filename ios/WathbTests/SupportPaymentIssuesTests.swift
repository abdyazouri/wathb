import XCTest
@testable import Wathb

/// «مشاكل دفعات الدعم»: the reports as GET admin/support-payments/ sends them, their order and their words.
final class SupportPaymentIssuesTests: XCTestCase {
    private let json = #"[{"id": "7", "business": "مخبز الأمل", "institution": "جمعية الأمل", "programme": "دعم الأجور","#
        + #" "week_number": 2, "week_start": "2026-12-12", "week_end": "2026-12-18", "verified_days": 3,"#
        + #" "amount": 7500, "amount_display": "75 ₪", "reference": "TRX-9", "status": "NOT_RECEIVED","#
        + #" "status_display": "قلت إنك لم تستلمها", "recorded_at": "2026-12-16T08:00:00+00:00","#
        + #" "responded_at": "2026-12-16T16:00:00+00:00", "resolved_at": null, "resolution_notes": ""},"#
        + #" {"id": "5", "business": "ورشة", "institution": "جمعية", "programme": "", "week_number": 1,"#
        + #" "week_start": "2026-12-05", "week_end": "2026-12-11", "amount": 2500, "amount_display": "25 ₪","#
        + #" "reference": "", "status": "NOT_RECEIVED", "recorded_at": "2026-12-09T08:00:00+00:00","#
        + #" "responded_at": "2026-12-09T10:00:00+00:00", "resolved_at": "2026-12-10T09:00:00+00:00","#
        + #" "resolution_notes": "وصلت متأخرة"},"#
        + #" {"id": "4", "business": "متجر", "institution": "جمعية", "programme": null, "week_number": 1,"#
        + #" "week_start": "2026-12-05", "week_end": "2026-12-11", "amount": 2500, "amount_display": "25 ₪","#
        + #" "reference": null, "status": "NOT_RECEIVED", "recorded_at": "2026-12-09T08:00:00+00:00","#
        + #" "responded_at": null, "resolved_at": "2026-12-12T09:00:00+00:00", "resolution_notes": "حُوّلت ثانية"}]"#

    private func rows() throws -> [SupportPaymentIssue] {
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        return try d.decode([SupportPaymentIssue].self, from: Data(json.utf8))
    }

    func testDecodesAndGroupsOpenFirst() throws {
        let all = try rows()
        XCTAssertEqual(all.first?.amount, 7500)
        // The server may send the closed ones first (PostgreSQL sorts nulls last): the open one still leads.
        let groups = SupportPaymentIssueRules.grouped(Array(all.reversed()))
        XCTAssertEqual(groups.open.map(\.id), ["7"])
        XCTAssertEqual(groups.resolved.map(\.id), ["4", "5"])  // latest closed first
    }

    func testTheCardsLines() throws {
        let all = try rows()
        let (open, closed, noProgramme) = (all[0], all[1], all[2])
        XCTAssertEqual(SupportPaymentIssueRules.programmeLine(open), "دعم الأجور · جمعية الأمل")
        XCTAssertEqual(SupportPaymentIssueRules.programmeLine(closed), "جمعية")
        XCTAssertEqual(SupportPaymentIssueRules.programmeLine(noProgramme), "جمعية")
        XCTAssertEqual(SupportPaymentIssueRules.weekLine(open), "الأسبوع ٢ · ١٢ ديسمبر ٢٠٢٦ – ١٨ ديسمبر ٢٠٢٦")
        XCTAssertEqual(SupportPaymentIssueRules.reportedLine(open), "أبلغت المنشأة: ١٦ ديسمبر ٢٠٢٦، ٦:٠٠ مساءً")
        XCTAssertEqual(SupportPaymentIssueRules.reportedLine(noProgramme), "أبلغت المنشأة: ٩ ديسمبر ٢٠٢٦، ١٠:٠٠ صباحًا")
        XCTAssertEqual(SupportPaymentIssueRules.closedLine(closed), "أُغلق: ١٠ ديسمبر ٢٠٢٦، ١١:٠٠ صباحًا")
        XCTAssertEqual([SupportPaymentIssueRules.badge(open), SupportPaymentIssueRules.badge(closed)], ["مفتوح", "أُغلق"])
        XCTAssertEqual(SupportPaymentIssueRules.confirmSubtitle(open), "مخبز الأمل — ٧٥ ₪")
        XCTAssertTrue(SupportPaymentIssueRules.confirmMessage.contains("ولا يغيّر سجل الدفعة"))
    }

    func testClosingMovesTheRowToTheClosedGroup() throws {
        let after = SupportPaymentIssueRules.resolving(try rows(), id: "7", at: "2026-12-18T09:00:00+00:00", notes: "تواصلنا")
        let groups = SupportPaymentIssueRules.grouped(after)
        XCTAssertTrue(groups.open.isEmpty)
        XCTAssertEqual(groups.resolved.map(\.id), ["7", "4", "5"])
        XCTAssertEqual(groups.resolved[0].resolutionNotes, "تواصلنا")
        XCTAssertEqual(groups.resolved[0].amount, 7500)  // the payment itself is unchanged
    }

    func testAMissingAmountIsAnError() {
        let broken = #"{"id": "1", "business": "م", "institution": "ج", "week_number": 1, "week_start": "2026-12-05","#
            + #" "week_end": "2026-12-11", "amount_display": "25 ₪", "recorded_at": "2026-12-09T08:00:00+00:00"}"#
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        XCTAssertThrowsError(try TolerantDecoding.decode(SupportPaymentIssue.self, from: Data(broken.utf8), using: d))
    }
}
