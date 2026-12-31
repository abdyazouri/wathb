import Foundation
import Observation

/// Whether «فرص العمل الممتدة» show at all (docs/PLACEMENTS.md, section 14): only while the server's rules carry the
/// `placements` object (the key exists only while PLACEMENTS_ENABLED), and for a worker only while they have something
/// to show (a placement on a list they are on, an application or a seat). A user on a server where placements are off,
/// or on no placement programme, sees the app exactly as before: no card, tab, menu item or form field.
enum PlacementsGate {
    /// The server's rules say placements are on.
    static func enabled(_ rules: AppRulesPayload? = AppRules.current) -> Bool { rules?.placements != nil }

    static func rules(_ payload: AppRulesPayload? = AppRules.current) -> PlacementsRules { payload?.placements ?? PlacementsRules() }

    /// The worker's entry points show only when the server says placements are on and the worker has something.
    static func workerShows(_ rules: AppRulesPayload? = AppRules.current, hasSomething: Bool?) -> Bool {
        enabled(rules) && hasSomething == true
    }

    /// One look at the lists: a visible placement, an application or a seat. Nothing is called while off.
    /// Returns the new answer (nil: could not load, keep what was known).
    static func checkWorker(_ client: any PlacementsClient, rules: AppRulesPayload? = AppRules.current) async -> Bool? {
        guard enabled(rules) else { return false }
        let placements = try? await client.placements()
        let seats = try? await client.seats()
        if let placements, !placements.isEmpty { return true }
        if let seats, !seats.isEmpty { return true }
        if placements != nil, seats != nil { return false }
        return nil
    }
}

/// What the worker's screens observe: whether the worker has something to show (nil until checked).
@MainActor
@Observable
final class PlacementsState {
    static let shared = PlacementsState()
    var workerHasSomething: Bool?

    var workerShows: Bool { PlacementsGate.workerShows(hasSomething: workerHasSomething) }

    func refreshWorker(_ client: any PlacementsClient = LivePlacementsClient()) async {
        if let answer = await PlacementsGate.checkWorker(client) { workerHasSomething = answer }
    }

    func set(_ hasSomething: Bool?) { workerHasSomething = hasSomething }
}

extension Assignment {
    /// A generated day of a placement seat: the assignment JSON carries placement_seat_id while the server is on.
    var isPlacementDay: Bool { placementSeatId != nil }
}

/// The server's errors the screens word themselves (never a raw error).
enum PlacementErrors {
    static let placementPeriod = "placement_period"
    /// A day of a placement is confirmed, paid and reported by period, from the seat's screen.
    static let periodOnly = "هذا يوم من فرصة عمل ممتدة: أجره يُدفع ويُؤكَّد عن الفترة كلها من صفحة المقعد، لا يومًا بيوم."

    /// The code the server sent in {"error": …}, or nil.
    static func code(_ data: Data?) -> String? {
        guard let data, let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
        return json["error"] as? String
    }
}

/// The screens' pure decisions (android PlacementLogic.kt): what is listed where, and what the worker or host reads.
enum PlacementLogic {
    static let weekdays: [(Int, String)] = [(0, "الاثنين"), (1, "الثلاثاء"), (2, "الأربعاء"), (3, "الخميس"), (4, "الجمعة"), (5, "السبت"), (6, "الأحد")]
    /// Saturday to Friday, as the week is read in Gaza.
    static let weekOrder = [5, 6, 0, 1, 2, 3, 4]

    static func weekdayNames(_ days: [Int]) -> String {
        weekOrder.filter { days.contains($0) }.compactMap { d in weekdays.first { $0.0 == d }?.1 }.joined(separator: "، ")
    }

    /// «المهام»: the ordinary day tasks apart from the generated days of placement seats, so nobody is confused.
    static func splitTasks(_ assignments: [Assignment]) -> (daily: [Assignment], placement: [Assignment]) {
        (assignments.filter { !$0.isPlacementDay }, assignments.filter { $0.isPlacementDay })
    }

    /// «أجوري» / «الالتزامات المالية»: a generated day's wage is never shown day by day; its period card is.
    static func dailyWages(_ wages: [WageObligation], placementAssignmentIds: Set<String>) -> [WageObligation] {
        wages.filter { !placementAssignmentIds.contains($0.assignment) }
    }

    /// The placements that matter to «طلباتي»: applied, offered, seated.
    static func mine(_ placements: [Placement]) -> [Placement] {
        placements.filter { $0.myApplication != nil || $0.mySeat != nil }
    }

    /// The seat's one-line state, in the worker's words.
    static func seatMessage(_ seat: Seat, pays: [PeriodPay]) -> String? {
        let late = pays.first { $0.isLate }
        let reason = seat.endReason ?? ""
        switch seat.status {
        case "OFFERED": return "عُرض عليك مقعد: راجع الشروط واقبل العرض مرة واحدة، أو ارفضه."
        case "ACCEPTED": return "قُبل مقعدك. تبدأ أيام العمل في تاريخ البداية وتظهر هنا يومًا بيوم."
        case "PAUSED_UNPAID":
            if let m = late?.lateMessage, !m.isEmpty { return m }
            return "توقف المقعد لتأخر أجر الفترة. تُستأنف الأيام حين تسجّل الجهة المستضيفة الدفع، والأيام الفائتة لا تُحتسب."
        case "WITHDRAWN": return "انسحبت من هذا المقعد" + (reason.isEmpty ? "." : ". السبب: \(reason)")
        case "TERMINATED": return "أُنهي هذا المقعد" + (reason.isEmpty ? "." : ". \(reason)")
        case "COMPLETED": return "اكتمل المقعد بانتهاء فرصة العمل الممتدة. أيامك المسجَّلة تبقى مستحقة حتى تُدفع."
        default: return nil
        }
    }

    /// What the worker reads on a period card besides its status.
    static func periodMessage(_ pp: PeriodPay) -> String? {
        if pp.isLate, let m = pp.lateMessage, !m.isEmpty { return m }
        if pp.isLate { return "تأخر أجر هذه الفترة عن موعده. أُبلغت المؤسسة ووَثْب." }
        if pp.awaitsWorker {
            if let h = pp.reportHint, !h.isEmpty { return h }
            return "أعلنت الجهة المستضيفة دفع أجر الفترة. أكّد الاستلام مرة واحدة عن الفترة كلها، أو أبلغ إن كان ناقصًا أو لم يصل."
        }
        switch pp.status {
        case "DISPUTED": return "أبلغت عن مشكلة في أجر هذه الفترة، ويحسمها مشرف وَثْب."
        case "VERIFIED": return "أُكّد استلام أجر هذه الفترة. أيامها الآن موثّقة."
        case "OPEN": return "الفترة جارية: يُجمع أجر أيامها المسجَّلة ويُدفع بعد نهايتها."
        case "DUE": return "أُغلقت الفترة. موعد الدفع \(ArabicFormat.date(pp.effectiveDueDate))."
        default: return nil
        }
    }

    /// The extension request on a period, in the worker's or host's words.
    static func extensionMessage(_ pp: PeriodPay) -> String? {
        guard let e = pp.extensionRequest else { return nil }
        let until = ArabicFormat.date(e.requestedUntil)
        let decider = (e.deciderDisplay ?? "").isEmpty ? "المؤسسة" : e.deciderDisplay!
        switch e.status {
        case "PENDING": return "طُلب تمديد موعد الدفع إلى \(until)، ويقرر فيه \(decider)."
        case "REROUTED": return "حُوِّل طلب التمديد إلى المؤسسة ليقرر فيه مدير البرنامج. الموعد الحالي \(ArabicFormat.date(pp.effectiveDueDate))."
        case "APPROVED":
            let by = (e.decidedAsDisplay ?? "").isEmpty ? "" : " (قرره \(e.decidedAsDisplay!))"
            return "قُبل تمديد موعد الدفع إلى \(until)\(by)."
        case "REFUSED": return "رُفض طلب التمديد. يبقى موعد الدفع \(ArabicFormat.date(pp.effectiveDueDate))."
        default: return nil
        }
    }

    static let untilRequired = "حدّد التاريخ المطلوب للدفع."
    static let untilNotAfter = "التاريخ المطلوب يجب أن يكون بعد موعد الدفع الحالي."
    static func tooLong(_ maxDays: Int) -> String { "أقصى تمديد في الطلب الواحد \(String(maxDays).arabicDigits) يومًا بعد موعد الدفع الحالي." }

    /// The client-side check of an extension date, before the server's (the same rule). Dates are YYYY-MM-DD.
    static func extensionDateError(until: String?, effectiveDue: String, maxDays: Int) -> String? {
        guard let wanted = isoDay(until) else { return untilRequired }
        guard let due = isoDay(effectiveDue) else { return nil }
        if wanted <= due { return untilNotAfter }
        if let limit = Calendar(identifier: .gregorian).date(byAdding: .day, value: maxDays, to: due), wanted > limit { return tooLong(maxDays) }
        return nil
    }

    static func isoDay(_ s: String?) -> Date? {
        guard let s, s.count >= 10 else { return nil }
        let f = DateFormatter(); f.calendar = Calendar(identifier: .gregorian); f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC"); f.dateFormat = "yyyy-MM-dd"
        return f.date(from: String(s.prefix(10)))
    }

    /// A placement form's checks before the server's.
    static func placementFormError(title: String, startDate: String, endDate: String, weekdays: [Int], startTime: String,
                                   endTime: String, wageIls: Int?, seats: Int?) -> String? {
        if title.isBlank { return "اكتب عنوان فرصة العمل الممتدة." }
        if startDate.isEmpty || endDate.isEmpty { return "اختر تاريخي البداية والنهاية." }
        if endDate < startDate { return "تاريخ النهاية يجب أن يكون في تاريخ البداية أو بعده." }
        if weekdays.isEmpty { return "اختر يوم عمل واحدًا في الأسبوع على الأقل." }
        if startTime.isEmpty || endTime.isEmpty || endTime <= startTime { return "يجب أن يكون وقت الانتهاء بعد وقت البدء." }
        guard let wageIls, wageIls > 0 else { return "اكتب الأجر اليومي بالشيكل." }
        guard let seats, (1...200).contains(seats) else { return "عدد المقاعد من ١ إلى ٢٠٠." }
        return nil
    }

    /// The per-day wage actions a generated day never offers: the period screen is the way.
    static func showsDailyWageActions(_ assignment: Assignment?) -> Bool { assignment?.isPlacementDay != true }

    /// The admin's marks: which wage ids belong to which period pay (AWAITING_ACK, DISPUTED, DECLARED periods only).
    static func marks(_ details: [PeriodPay]) -> [String: PeriodPay] {
        var map: [String: PeriodPay] = [:]
        for pay in details where ["AWAITING_ACK", "DISPUTED", "DECLARED"].contains(pay.status) {
            for day in pay.days ?? [] { if let id = day.wageId { map[id] = pay } }
        }
        return map
    }
}
