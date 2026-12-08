import XCTest
@testable import Wathb

/// «برنامج جديد»: the four-step form's checks, shekels → agorot, and the stage label.
final class ProgrammeFormModelTests: XCTestCase {
    private let association = InstitutionRef(id: 7, name: "جمعية مثال", kind: "ASSOCIATION", kindDisplay: "جمعية")
    private let fund = InstitutionRef(id: 9, name: "صندوق وَثْب", kind: "WATHB_FUND", kindDisplay: "صندوق وَثْب")

    private func date(_ s: String) -> Date { APIDate.date(s)! }

    private func validModel() -> ProgrammeFormModel {
        let m = ProgrammeFormModel()
        m.name = "  برنامج المخابز "
        m.institution = association
        m.category = "FOOD"
        m.startDate = date("2027-01-02")
        m.endDate = date("2027-01-29")
        m.referenceWage = "٤٠"
        m.supportPerDay = "20"
        m.budget = "18,000"
        return m
    }

    // MARK: Shekels → agorot

    func testShekelsToAgorot() {
        XCTAssertEqual(Shekels.agorot("40"), 4000)
        XCTAssertEqual(Shekels.agorot("٤٠"), 4000)
        XCTAssertEqual(Shekels.agorot("12.5"), 1250)
        XCTAssertEqual(Shekels.agorot("١٢٫٥٠"), 1250)
        XCTAssertEqual(Shekels.agorot("0.05"), 5)
        XCTAssertEqual(Shekels.agorot("1,000"), 100000)
        XCTAssertEqual(Shekels.agorot("١٬٠٠٠"), 100000)
        XCTAssertEqual(Shekels.agorot(" 7 "), 700)
        XCTAssertEqual(Shekels.agorot("0"), 0)
        for bad in ["", "abc", "-5", "12.345", "1.2.3", "٤٠ ₪x"] {
            XCTAssertNil(Shekels.agorot(bad), bad)
        }
        XCTAssertEqual(Shekels.text(4000), "40")
        XCTAssertEqual(Shekels.text(1250), "12.50")
        XCTAssertEqual(Shekels.text(5), "0.05")
    }

    // MARK: Steps

    func testBasicsNeedNameInstitutionAndCategory() {
        let m = ProgrammeFormModel()
        let e = m.errors(.basics)
        XCTAssertNotNil(e[.name])
        XCTAssertNotNil(e[.institution])
        XCTAssertNotNil(e[.category])
        XCTAssertFalse(m.canContinue(.basics))
        XCTAssertTrue(validModel().canContinue(.basics))
    }

    func testFundOnlyForTheWathbFund() {
        let m = validModel()
        XCTAssertEqual(m.allowedFundingPaths, ["INSTITUTION_INDIRECT", "INSTITUTION_DIRECT"])
        m.fundingPath = "FUND"
        XCTAssertEqual(m.errors(.basics)[.fundingPath], "مسار صندوق وَثْب لمؤسسة صندوق وَثْب فقط.")
        m.institution = fund
        XCTAssertEqual(m.allowedFundingPaths, ["FUND"])
        XCTAssertEqual(m.fundingPath, "FUND")
        XCTAssertNil(m.errors(.basics)[.fundingPath])
        m.institution = association  // back to an association: FUND is not allowed, the path follows
        XCTAssertEqual(m.fundingPath, "INSTITUTION_INDIRECT")
    }

    func testMoneyChecks() {
        let m = validModel()
        XCTAssertTrue(m.canContinue(.money))
        m.supportPerDay = "40.01"
        XCTAssertEqual(m.errors(.money)[.supportPerDay], "حصة الدعم لليوم لا تزيد على الأجر اليومي المرجعي.")
        m.supportPerDay = "40"
        XCTAssertNil(m.errors(.money)[.supportPerDay])
        m.endDate = date("2027-01-01")
        XCTAssertNotNil(m.errors(.money)[.endDate])
        m.endDate = date("2027-01-02")  // a one-day programme is fine
        XCTAssertNil(m.errors(.money)[.endDate])
        m.budget = "0"
        XCTAssertEqual(m.errors(.money)[.budget], "الميزانية يجب أن تكون أكبر من صفر.")
        m.budget = "كثير"
        XCTAssertEqual(m.errors(.money)[.budget], "اكتب الميزانية بالشيكل.")
        m.referenceWage = ""
        XCTAssertNotNil(m.errors(.money)[.referenceWage])
        m.operatingDays = 8
        XCTAssertNotNil(m.errors(.money)[.operatingDays])
    }

    func testRequestSendsAgorot() {
        let m = validModel()
        m.operatingDays = 5
        XCTAssertEqual(m.request, ProgrammeCreateRequest(
            name: "برنامج المخابز", institution: 7, fundingPath: "INSTITUTION_INDIRECT", category: "FOOD",
            startDate: "2027-01-02", endDate: "2027-01-29", referenceDailyWage: 4000, supportPerDay: 2000,
            operatingDaysPerWeek: 5, supportBudget: 1_800_000))
        m.supportPerDay = "50"
        XCTAssertNil(m.request)
        XCTAssertEqual(m.firstStepWithErrors, .money)
    }

    func testWeeklyCapIsCapacityTimesOperatingDays() {
        let m = validModel()
        XCTAssertEqual(m.weeklyCap(capacity: 3), 18)
        m.operatingDays = 5
        XCTAssertEqual(m.weeklyCap(capacity: 3), 15)
    }

    func testServerErrorsGoToTheirFieldAndClearWhenEdited() {
        let m = validModel()
        m.step = .review
        m.apply(serverErrors: ["detail": "تحقق من البيانات.",
                               "errors": ["support_per_day": ["حصة الدعم لليوم لا تزيد على الأجر اليومي المرجعي."]]])
        XCTAssertEqual(m.step, .money)
        XCTAssertFalse(m.canContinue(.money))
        XCTAssertNil(m.request)
        m.supportPerDay = "15"
        XCTAssertTrue(m.canContinue(.money))
        XCTAssertNotNil(m.request)
    }

    // MARK: Stage

    func testStageLabels() {
        XCTAssertEqual(ProgrammeLabels.stage("BEFORE_START"), "قبل البدء")
        XCTAssertEqual(ProgrammeLabels.stage("RUNNING"), "جارٍ")
        XCTAssertEqual(ProgrammeLabels.stage("ENDED"), "منتهٍ")
        XCTAssertEqual(ProgrammeLabels.stage("OTHER"), "OTHER")
    }
}
