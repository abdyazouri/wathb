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

/// Who reads a period's card: the same status is told in each one's own words.
enum PeriodViewer { case worker, host, admin }

/// A row of the admin's lists: an ordinary day's item alone, or one row for a whole period's items.
enum AdminRow<T> {
    case single(T)
    case period(PeriodPay, [T])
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

    /// What a period card says besides its status, in the viewer's own words: the worker is asked to confirm or
    /// report, the host is told what to record and what the pause means, the admin reads who waits for whom. The
    /// server's sentence (late_message, report_hint) comes first: it is already written for the viewer's role.
    static func periodMessage(_ pp: PeriodPay, viewer: PeriodViewer = .worker) -> String? {
        let since = (pp.lateSince ?? "").isEmpty ? "" : " منذ \(ArabicFormat.date(pp.lateSince))"
        let reference = (pp.transactionReference ?? "").isEmpty ? "" : " برقم العملية \(pp.transactionReference!.ltrIsolated)"
        let declared = pp.status == "AWAITING_ACK" || pp.status == "DECLARED"
        switch viewer {
        case .worker:
            if pp.isLate, let m = pp.lateMessage, !m.isEmpty { return m }
            if pp.isLate { return "تأخر أجر هذه الفترة عن موعده\(since). أُبلغت المؤسسة ووَثْب، وتوقفت أيام العمل حتى يُسجَّل الدفع." }
            if pp.awaitsWorker, let h = pp.reportHint, !h.isEmpty { return h }
            if declared { return "أعلنت الجهة المستضيفة دفع أجر الفترة. أكّد الاستلام مرة واحدة عن الفترة كلها، أو أبلغ إن كان ناقصًا أو لم يصل." }
            switch pp.status {
            case "DISPUTED": return "أبلغت عن مشكلة في أجر هذه الفترة، ويحسمها مشرف وَثْب."
            case "VERIFIED": return "أُكّد استلام أجر هذه الفترة. أيامها الآن موثّقة."
            case "OPEN": return "الفترة جارية: يُجمع أجر أيامها المسجَّلة ويُدفع بعد نهايتها."
            case "DUE": return "أُغلقت الفترة، وأجرها مستحق في موعده المذكور أعلاه."
            default: return nil
            }
        case .host:
            if pp.isLate { return "تأخر أجر هذه الفترة عن موعده\(since). المقعد متوقف: سجّل الدفع ليستأنف العامل عمله، والأيام الفائتة أثناء التوقف لا تُحتسب. أُبلغت المؤسسة ووَثْب." }
            if declared { return "سُجِّل الدفع\(reference). بانتظار تأكيد العامل مرة واحدة عن الفترة كلها." }
            switch pp.status {
            case "DISPUTED": return "أبلغ العامل أن الأجر ناقص أو لم يصل. يحسم مشرف وَثْب نزاع أيام الفترة."
            case "VERIFIED": return "أكّد العامل استلام أجر الفترة. أيامها الآن موثّقة."
            case "OPEN": return "الفترة جارية: يُجمع أجر أيامها المسجَّلة، وتُغلق بعد نهايتها."
            case "DUE": return "أُغلقت الفترة. حوّل المبلغ كاملًا إلى محفظة العامل وسجّل رقم العملية قبل الموعد المذكور أعلاه."
            default: return nil
            }
        case .admin:
            if pp.isLate { return "تأخر أجر هذه الفترة عن موعده\(since). المقعد متوقف حتى تسجّل الجهة المستضيفة الدفع، وأُبلغت المؤسسة." }
            if declared { return "سجّلت الجهة المستضيفة الدفع\(reference)، وبانتظار تأكيد العامل مرة واحدة عن الفترة كلها." }
            switch pp.status {
            case "DISPUTED": return "أبلغ العامل عن مشكلة في أجر الفترة. يُحسم النزاع عن أيام الفترة كلها من «نزاعات الأجور»."
            case "VERIFIED": return "أكّد العامل استلام أجر الفترة. أيامها موثّقة."
            case "OPEN": return "الفترة جارية لدى الجهة المستضيفة، وتُغلق بعد نهايتها."
            case "DUE": return "أُغلقت الفترة، وأجرها مستحق لدى الجهة المستضيفة في الموعد المذكور أعلاه."
            default: return nil
            }
        }
    }

    // MARK: a generated day, on the worker's day screen

    /// The words of a placement day; the daily screen keeps its own words, never changed there.
    enum DayWords {
        static let title = "يوم العمل"
        static let status = "حالة اليوم"
        static let finish = "إتمام اليوم"
        static let host = "الجهة المستضيفة"
        static let byHost = "(سجّلته الجهة المستضيفة)"
        static let request = "سيصل طلب تأكيد يومك إلى الجهة المستضيفة. إن لم ترد خلال ٢٤ ساعة يُسجَّل اليوم تلقائيًا، ويُدفع أجره مع الفترة."
        static let sent = "✓ أرسلت طلب تأكيد يومك. بانتظار الجهة المستضيفة، ويُسجَّل تلقائيًا بعد ٢٤ ساعة إن لم ترد."
        static let sentToast = "أُرسل طلب تأكيد اليوم"
        static let hostRecorded = "سجّلت الجهة المستضيفة إتمام اليوم. هل هذا صحيح؟"
        static let recorded = "✓ سُجِّل اليوم."
        static let disputed = "اعتُرض على إتمام اليوم، والنزاع لدى مشرف وَثْب."
        static let hostCard = "أتمّ العامل يوم العمل ويطلب تأكيده. إن لم ترد خلال ٢٤ ساعة يُسجَّل اليوم تلقائيًا."
        static let upcoming = "قادم"
        /// Where the daily screen offers «إلغاء المهمة»: a placement day is never cancelled one by one (the server refuses).
        static let noCancelWorker = "لا يُلغى يوم من فرصة عمل ممتدة. إن تعذّر حضورك فأضف عذرًا من صفحة المقعد، وللخروج من الفرصة استخدم «الانسحاب من المقعد»."
        static let noCancelHost = "لا يُلغى يوم من فرصة عمل ممتدة. إن لم يحضر العامل يُسجَّل غيابه تلقائيًا، ولإنهاء المقعد استخدم «طلب إنهاء المقعد»."
        /// Before the work date: «يبدأ ١ يناير ٢٠٢٧ الساعة ٨:٠٠ صباحًا», no dash.
        static func upcomingLine(date: String, time: String) -> String { "يبدأ \(date) الساعة \(time)" }
        // the host's «المهام» card of a placement day (section 9: never recorded by the host alone)
        static let hostConfirm = "تأكيد إتمام اليوم"
        static let hostRecordDialog = "يُرسل تسجيلك إلى العامل ليؤكده، ويُسجَّل اليوم عند تأكيده. لا يُسجَّل اليوم من دون العامل."
        static let hostRecordToast = "أُرسل التسجيل إلى العامل ليؤكده"
        static let hostWaiting = "سجّلت إتمام اليوم، وهو بانتظار تأكيد العامل."
        static let hostRecordedDone = "سُجِّل اليوم، ويُدفع أجره مع الفترة."
        static let hostAbsent = "سُجِّل هذا اليوم غيابًا، ولا يُسجَّل إتمامه. للعامل أن يضيف عذرًا من صفحة مقعده."
        static let hostExcused = "أضاف العامل عذرًا عن غيابه، ولا يُسجَّل اليوم."
        static let workerAbsent = "سُجِّل هذا اليوم غيابًا، فلا يُسجَّل حضوره ولا إتمامه. إن كان لك عذر فأضفه من صفحة المقعد."
        static let all = [title, status, finish, host, byHost, request, sent, sentToast, hostRecorded, recorded, disputed, hostCard,
                          upcoming, noCancelWorker, noCancelHost, upcomingLine(date: "٢ يناير ٢٠٢٧", time: "٨:٠٠ صباحًا"),
                          hostConfirm, hostRecordDialog, hostRecordToast, hostWaiting, hostRecordedDone, hostAbsent, hostExcused, workerAbsent]
    }

    /// What the host's card of a placement day offers, from the seat calendar's state (the server's `placements.state`).
    enum HostDayAction { case none, record, confirm, waitingWorker, recorded, absent, excused, disputed }

    /// «قادم» or «حضر» on the work day itself: the host may record the day, a request the worker confirms (record).
    /// «أتمّ» by the worker: confirm or «لم يتم العمل»; «أتمّ» by the host: waiting for the worker. «مسجَّل» and «موثّق»:
    /// nothing to press. «غائب» and «غائب بعذر»: nothing to press, the sentence that points to the excuse. Before the
    /// work date: nothing (the server refuses too).
    static func hostDayAction(state: String?, completionStatus: String?, requestedByWorker: Bool?, isWorkDay: Bool,
                              assignmentStatus: String) -> HostDayAction {
        guard ["ACCEPTED", "ACTIVE", "COMPLETED"].contains(assignmentStatus) else { return .none }
        if completionStatus == "DISPUTED" { return .disputed }
        switch state {
        case "ABSENT": return .absent
        case "EXCUSED": return .excused
        case "RECORDED", "VERIFIED": return .recorded
        case "DONE": return requestedByWorker == true ? .confirm : .waitingWorker
        case "ATTENDED", "UPCOMING": return isWorkDay ? .record : .none
        default: return .none
        }
    }

    /// The worker's day screen: an absent or excused day offers no check-in and no finish.
    static func dayClosed(_ state: String?) -> Bool { state == "ABSENT" || state == "EXCUSED" }

    /// The day screen's heading on a placement day, the same state the seat's calendar shows for the same day: «قادم»
    /// until the worker checks in, «حضر» after, «أتمّ» once the day is marked done, «مسجَّل» once the host confirmed it.
    /// It changes nothing about when check-in is allowed.
    static func dayHeading(attended: Bool, completionStatus: String?) -> String {
        if completionStatus == "CONFIRMED" { return "مسجَّل" }
        if completionStatus == "SUBMITTED" { return "أتمّ" }
        return attended ? "حضر" : "قادم"
    }

    /// «قررته المؤسسة» or «قرره مشرف وَثْب»: who decided an extension, with the right agreement.
    static func decidedBy(_ decidedAs: String?, display: String?) -> String {
        switch decidedAs {
        case "INSTITUTION": return "قررته المؤسسة"
        case "WATHB": return "قرره مشرف وَثْب"
        default: return (display ?? "").isEmpty ? "" : "بقرار من \(display!)"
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
            let who = decidedBy(e.decidedAs, display: e.decidedAsDisplay)
            return "قُبل تمديد موعد الدفع إلى \(until)\(who.isEmpty ? "" : " (\(who))")."
        case "REFUSED": return "رُفض طلب التمديد. يبقى موعد الدفع \(ArabicFormat.date(pp.effectiveDueDate))."
        default: return nil
        }
    }

    /// «برنامج التشغيل الممتد»: the programme's name after the word, never the word twice.
    static func programmeLine(_ name: String) -> String {
        let n = name.trimmingCharacters(in: .whitespaces)
        return n.hasPrefix("برنامج") ? n : "برنامج \(n)"
    }

    /// «المتقدّمون» on the host's screen: the applications not yet decided and the refused or withdrawn ones. An
    /// application whose worker was offered a seat lives under «المقاعد» with the seat's real state (offered, accepted,
    /// active, paused, withdrawn …), never here as «معروضة».
    static func applicantsShown(_ applications: [PlacementApplication]) -> [PlacementApplication] {
        applications.filter { $0.status != "OFFERED" }
    }

    static func applicantsUnderSeats(_ applications: [PlacementApplication]) -> Int { applications.filter { $0.status == "OFFERED" }.count }

    // MARK: the seat's frozen terms

    static func seatTerm(_ seat: Seat, _ key: String) -> String {
        switch seat.termsSnapshot?[key] {
        case .string(let s)?: return s
        case .number(let n)?: return n == n.rounded() ? String(Int(n)) : String(n)
        default: return ""
        }
    }

    static func seatWeekdays(_ seat: Seat) -> [Int] {
        guard case .array(let values)? = seat.termsSnapshot?["working_weekdays"] else { return [] }
        return values.compactMap(\.int)
    }

    static func seatGraceDays(_ seat: Seat) -> Int? { seat.termsSnapshot?["pay_grace_days"]?.int }

    /// The first working day on or after today (Python weekdays: 0 Monday … 6 Sunday), within the end date.
    static func firstWorkingDay(start startIso: String, end endIso: String, weekdays: [Int], today: Date) -> Date? {
        guard !weekdays.isEmpty, let start = isoDay(ArabicFormat.gazaDate(startIso)) else { return nil }
        let end = isoDay(ArabicFormat.gazaDate(endIso)) ?? Date.distantFuture
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        let todayDay = calendar.startOfDay(for: today)
        var day = todayDay > start ? todayDay : start
        for _ in 0..<7 {
            if day > end { return nil }
            let python = (calendar.component(.weekday, from: day) + 5) % 7  // Sunday 1 → 6, Monday 2 → 0
            if weekdays.contains(python) { return day }
            day = calendar.date(byAdding: .day, value: 1, to: day) ?? day
        }
        return nil
    }

    static func dayName(_ day: Date) -> String {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        let python = (calendar.component(.weekday, from: day) + 5) % 7
        return weekdays.first { $0.0 == python }?.1 ?? ""
    }

    static func isoString(_ day: Date) -> String {
        let f = DateFormatter(); f.calendar = Calendar(identifier: .gregorian); f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC"); f.dateFormat = "yyyy-MM-dd"
        return f.string(from: day)
    }

    /// The empty «أيام العمل» of a seat with no day yet: «أول يوم عمل: الأحد ٣ يناير. تظهر أيامك هنا يومًا بيوم.»
    static func firstDayLine(_ seat: Seat, today: Date = Date()) -> String {
        // today as a Gaza date, read at UTC midnight like the rest of the day arithmetic here
        let gazaToday = isoDay(ArabicFormat.gazaDate(ISO8601DateFormatter().string(from: today))) ?? today
        guard let first = firstWorkingDay(start: seatTerm(seat, "start_date"), end: seatTerm(seat, "end_date"), weekdays: seatWeekdays(seat), today: gazaToday)
        else { return "تظهر أيامك هنا يومًا بيوم من تاريخ البداية." }
        return "أول يوم عمل: \(dayName(first)) \(ArabicFormat.dayMonth(isoString(first))). تظهر أيامك هنا يومًا بيوم."
    }

    // MARK: the consent dialog

    /// One title and flowing paragraphs: the server's consent text opens with its own title line (dropped when the
    /// dialog shows it) and wraps sentences with hard line breaks (joined; a blank line still separates paragraphs).
    static func consentParts(title: String, text: String) -> (title: String, body: String) {
        var lines = text.trimmingCharacters(in: .whitespacesAndNewlines).components(separatedBy: "\n")
        if let first = lines.first?.trimmingCharacters(in: .whitespaces), first == title.trimmingCharacters(in: .whitespaces) || title.hasSuffix(first) {
            lines.removeFirst()
        }
        var paragraphs: [String] = []
        var current: [String] = []
        for line in lines {
            let t = line.trimmingCharacters(in: .whitespaces)
            if t.isEmpty {
                if !current.isEmpty { paragraphs.append(current.joined(separator: " ")); current = [] }
            } else {
                current.append(t)
            }
        }
        if !current.isEmpty { paragraphs.append(current.joined(separator: " ")) }
        return (title, paragraphs.joined(separator: "\n\n"))
    }

    // MARK: the admin's lists

    /// One row per period: the items (disputes, wages) whose wage belongs to a period pay are folded into one row for
    /// that period, in the place of their first item; an ordinary day's item stays a row of its own.
    static func groupByPeriod<T>(_ items: [T], wageId: (T) -> String?, pay: (String?) -> PeriodPay?) -> [AdminRow<T>] {
        var rows: [AdminRow<T>] = []
        var index: [Int: Int] = [:]
        for item in items {
            guard let p = pay(wageId(item)) else { rows.append(.single(item)); continue }
            if let i = index[p.id], case .period(let pay, let list) = rows[i] {
                rows[i] = .period(pay, list + [item])
            } else {
                index[p.id] = rows.count
                rows.append(.period(p, [item]))
            }
        }
        return rows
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
