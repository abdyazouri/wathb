import XCTest
@testable import Wathb

/// Tapping a notification: the same destinations as android; unknown types stay on the list.
final class NotificationRoutingTests: XCTestCase {
    private func go(_ type: String?, _ model: String? = nil, _ id: String? = nil, role: String = "BUSINESS")
        -> NotificationDestination {
        NotificationRouting.destination(type: type, relatedModel: model, relatedId: id, role: role)
    }

    func testSupportPayments() {
        XCTAssertEqual(go("SUPPORT_PAYMENT_RECORDED", "SupportPayment", "7"), .supportPayments)
        XCTAssertEqual(go("DAILY_SUPPORT_PAID", "Programme", "3"), .supportPayments)
        XCTAssertEqual(go("DAILY_SUPPORT_PAID", role: "WORKER"), .list)
    }

    func testOpportunities() {
        XCTAssertEqual(go("FUND_WEEK_ACTIVATED", "Programme", "3"), .opportunities)
        XCTAssertEqual(go("SUPPORTED_OPPORTUNITIES", "WeeklyCheck", "1", role: "WORKER"), .opportunities)
    }

    // «فرص العمل الممتدة»: the placement objects reuse the existing notification types.
    func testPlacementNotificationsOpenThePlacementOrTheSeat() {
        XCTAssertEqual(go("JOB_OFFER", "Placement", "5", role: "WORKER"), .placement(5))
        XCTAssertEqual(go("APPLICATION_REJECTED", "PlacementApplication", "5", role: "WORKER"), .placement(5))
        XCTAssertEqual(go("WORKER_ABSENCE", "PlacementSeat", "21", role: "WORKER"), .seat(21))
        XCTAssertEqual(go(nil, "PlacementSeat", "21", role: "WORKER"), .seat(21))
        XCTAssertEqual(go("APPLICATION_ACCEPTED", "Placement", "5"), .placement(5))
        XCTAssertEqual(go("ASSIGNMENT_CANCELLED", "PlacementSeat", "21"), .seat(21))
        // A period's pay: the host transfers it; the worker confirms it from the seat under «شغلي».
        XCTAssertEqual(go("WAGE_DUE", "PeriodPay", "31"), .periodPay(31))
        XCTAssertEqual(go("PAYMENT_DECLARED", "PeriodPay", "31", role: "WORKER"), .myWork)
        XCTAssertEqual(go("WAGE_DUE", "PayExtensionRequest", "4", role: "WORKER"), .myWork)
        XCTAssertEqual(go("ADMIN_ANNOUNCEMENT", "PayExtensionRequest", "4"), .list)
        // A broken id falls back to the list; an admin is never routed into the apps' placement screens.
        XCTAssertEqual(go(nil, "PlacementSeat", "x", role: "WORKER"), .list)
        XCTAssertEqual(go("WAGE_DUE", "PeriodPay", "31", role: "ADMIN"), .list)
    }

    func testAssignmentAndWage() {
        for type in ["WORKER_ABSENCE", "WAGE_REMINDER_1D", "WAGE_UNPAID_1D"] {
            XCTAssertEqual(go(type, "Assignment", "a-1", role: "WORKER"), .assignment("a-1"), type)
        }
        XCTAssertEqual(go("WAGE_UNPAID_1D", "Assignment", ""), .list)
    }

    func testTheWalletAndSupportReminders() {
        XCTAssertEqual(go("SUPPORT_PAYMENT_REMINDER", "SupportPayment", "7"), .supportPayments)
        XCTAssertEqual(go("DAILY_SUPPORT_REMINDER", "Programme", "3"), .supportPayments)
        XCTAssertEqual(go("WAGE_WALLET_CHANGED", "WorkerProfile", "9", role: "WORKER"), .account)
        XCTAssertEqual(go("PAYEE_WALLET_CHANGED", "Assignment", "a-1"), .assignment("a-1"))
    }

    func testTheReservedBalance() {
        for type in ["RESERVE_REQUEST", "RESERVE_SEAT_FUNDED", "RESERVE_SEAT_LOST", "RESERVE_WEEK_NOT_RUNNING",
                     "RESERVE_TOPUP", "RESERVE_REFUND"] {
            XCTAssertEqual(go(type, "ReserveSeat", "4"), .reserve, type)
        }
        XCTAssertEqual(go("RESERVE_REQUEST", role: "WORKER"), .list)
        XCTAssertEqual(go("RESERVE_SHORT", "WagePayout", "1", role: "ADMIN"), .list)
    }

    func testTheAdminsDecisionOnAnApplicantOpensTheApplicants() {
        XCTAssertEqual(go("APPLICANT_DECIDED_BY_ADMIN", "JobListing", "j-1"), .jobApplicants("j-1"))
    }

    func testAccountJobsAndUnknown() {
        XCTAssertEqual(go("PASSWORD_CHANGED"), .account)
        XCTAssertEqual(go("JOB_OFFER", "JobListing", "j-1", role: "WORKER"), .job("j-1"))
        XCTAssertEqual(go("JOB_OFFER", "JobListing", "j-1"), .jobApplicants("j-1"))
        XCTAssertEqual(go("SOMETHING_NEW", "Whatever", "1"), .list)
        XCTAssertEqual(go(nil, "SupportPayment", "5"), .supportPayments)  // an older server without the type
    }
}
