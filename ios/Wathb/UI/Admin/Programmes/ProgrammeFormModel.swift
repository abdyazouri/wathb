import Foundation
import Observation

/// «برنامج جديد» in four steps: الأساس، المدة والمال، المنشآت، المراجعة. Amounts are typed in shekels and sent in
/// agorot. The checks here mirror the server's; whatever the server still refuses comes back per field.
@Observable
final class ProgrammeFormModel {
    enum Step: Int, CaseIterable {
        case basics, money, businesses, review

        var title: String {
            switch self {
            case .basics: return "الأساس"
            case .money: return "المدة والمال"
            case .businesses: return "المنشآت"
            case .review: return "المراجعة"
            }
        }
    }

    enum Field: String, CaseIterable {
        case name, institution, fundingPath = "funding_path", payer, category, startDate = "start_date", endDate = "end_date"
        case referenceWage = "reference_daily_wage", supportPerDay = "support_per_day"
        case operatingDays = "operating_days_per_week", budget = "support_budget"

        var step: Step {
            switch self {
            case .name, .institution, .fundingPath, .payer, .category: return .basics
            default: return .money
            }
        }
    }

    // Editing a field clears what the server said about it.
    var step: Step = .basics
    var name = "" { didSet { serverErrors[.name] = nil } }
    var institution: InstitutionRef? {
        didSet {
            serverErrors[.institution] = nil
            if !allowedFundingPaths.contains(fundingPath) { fundingPath = allowedFundingPaths.first ?? "" }
        }
    }
    var fundingPath = "INSTITUTION_INDIRECT" {
        didSet {
            serverErrors[.fundingPath] = nil
            if fundingPath == "FUND" { payer = "INSTITUTION" }
        }
    }
    /// Who pays the businesses: INSTITUTION, or WATHB («وَثْب يدفع عنكم», only with app/config wathb_pays_enabled).
    var payer = "INSTITUTION" { didSet { serverErrors[.payer] = nil } }
    var category = "" { didSet { serverErrors[.category] = nil } }
    var startDate: Date { didSet { serverErrors[.startDate] = nil; serverErrors[.endDate] = nil } }
    var endDate: Date { didSet { serverErrors[.startDate] = nil; serverErrors[.endDate] = nil } }
    var referenceWage = "" { didSet { serverErrors[.referenceWage] = nil; serverErrors[.supportPerDay] = nil } }
    var supportPerDay = "" { didSet { serverErrors[.supportPerDay] = nil } }
    var operatingDays = 6 { didSet { serverErrors[.operatingDays] = nil } }
    var budget = "" { didSet { serverErrors[.budget] = nil } }
    var suggestions: [SuggestedBusiness] = []
    var selected: Set<Int> = []
    /// What the server refused, per field (cleared when the field's step is shown again).
    var serverErrors: [Field: String] = [:]

    init(today: Date = Date()) {
        let calendar = Calendar(identifier: .gregorian)
        let start = calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: today)) ?? today
        startDate = start
        endDate = calendar.date(byAdding: .day, value: 27, to: start) ?? today  // four weeks
    }

    /// FUND only for the Wathb Fund institution, which has no other path.
    var allowedFundingPaths: [String] {
        institution?.kind == "WATHB_FUND" ? ["FUND"] : ["INSTITUTION_INDIRECT", "INSTITUTION_DIRECT"]
    }

    var referenceWageAgorot: Int? { Shekels.agorot(referenceWage) }
    var supportPerDayAgorot: Int? { Shekels.agorot(supportPerDay) }
    var budgetAgorot: Int? { Shekels.agorot(budget) }

    func weeklyCap(capacity: Int) -> Int { capacity * operatingDays }

    // MARK: Checks

    func errors(_ step: Step) -> [Field: String] {
        var e: [Field: String] = [:]
        switch step {
        case .basics:
            if name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { e[.name] = "اكتب اسم البرنامج." }
            if institution == nil { e[.institution] = "اختر المؤسسة." }
            if institution != nil, !allowedFundingPaths.contains(fundingPath) {
                e[.fundingPath] = "مسار صندوق وَثْب لمؤسسة صندوق وَثْب فقط."
            }
            if category.isEmpty { e[.category] = "اختر فئة فرص العمل." }
        case .money:
            if APIDate.string(endDate) < APIDate.string(startDate) {
                e[.endDate] = "تاريخ النهاية يجب أن يكون في تاريخ البداية أو بعده."
            }
            let wage = referenceWageAgorot
            if wage == nil { e[.referenceWage] = "اكتب الأجر اليومي المرجعي بالشيكل." }
            else if wage == 0 { e[.referenceWage] = "الأجر اليومي المرجعي أكبر من صفر." }
            if let support = supportPerDayAgorot {
                if support == 0 { e[.supportPerDay] = "حصة الدعم لليوم أكبر من صفر." }
                else if let wage, support > wage { e[.supportPerDay] = "حصة الدعم لليوم لا تزيد على الأجر اليومي المرجعي." }
            } else {
                e[.supportPerDay] = "اكتب حصة الدعم لليوم بالشيكل."
            }
            if !(1...7).contains(operatingDays) { e[.operatingDays] = "أيام التشغيل من ١ إلى ٧." }
            if let b = budgetAgorot { if b == 0 { e[.budget] = "الميزانية يجب أن تكون أكبر من صفر." } }
            else { e[.budget] = "اكتب الميزانية بالشيكل." }
        case .businesses, .review:
            break
        }
        return e.merging(serverErrors.filter { $0.key.step == step }) { local, _ in local }
    }

    func canContinue(_ step: Step) -> Bool { errors(step).isEmpty }

    /// The first step that still has an error, or nil when everything is ready to send.
    var firstStepWithErrors: Step? { Step.allCases.first { !errors($0).isEmpty } }

    // MARK: Request

    /// nil while a step still has an error.
    var request: ProgrammeCreateRequest? {
        guard firstStepWithErrors == nil, let institution, let wage = referenceWageAgorot,
              let support = supportPerDayAgorot, let budget = budgetAgorot else { return nil }
        return ProgrammeCreateRequest(
            name: name.trimmingCharacters(in: .whitespacesAndNewlines), institution: institution.id,
            fundingPath: fundingPath, category: category, startDate: APIDate.string(startDate),
            endDate: APIDate.string(endDate), referenceDailyWage: wage, supportPerDay: support,
            operatingDaysPerWeek: operatingDays, supportBudget: budget,
            payer: payer == "WATHB" && fundingPath != "FUND" ? "WATHB" : nil)
    }

    /// The server's {"errors": {field: [message]}} (or {"invalid": [...]}): shown on their fields, and the form goes
    /// back to the first step with one.
    func apply(serverErrors raw: [String: Any]) {
        var mapped: [Field: String] = [:]
        if let errors = raw["errors"] as? [String: Any] {
            for (key, value) in errors {
                guard let field = Field(rawValue: key) else { continue }
                mapped[field] = (value as? [String])?.first ?? (value as? String) ?? "قيمة غير صالحة."
            }
        }
        for key in (raw["invalid"] as? [String] ?? []) + (raw["missing"] as? [String] ?? []) {
            if let field = Field(rawValue: key), mapped[field] == nil { mapped[field] = "قيمة غير صالحة." }
        }
        serverErrors = mapped
        if let first = Step.allCases.first(where: { s in mapped.keys.contains { $0.step == s } }) { step = first }
    }

    func clearServerErrors(for step: Step) { serverErrors = serverErrors.filter { $0.key.step != step } }
}
