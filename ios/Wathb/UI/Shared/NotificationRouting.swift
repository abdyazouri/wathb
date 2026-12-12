import Foundation

/// Where tapping a notification goes (same mapping as android). Unknown types stay on the notifications list.
enum NotificationDestination: Equatable {
    case supportPayments
    case opportunities
    case assignment(String)
    case account
    case job(String)
    case jobApplicants(String)
    case list
}

enum NotificationRouting {
    static func destination(type: String?, relatedModel: String?, relatedId: String?, role: String?)
        -> NotificationDestination {
        let business = role == "BUSINESS"
        let id = (relatedId ?? "").isEmpty ? nil : relatedId
        switch type {
        case "SUPPORT_PAYMENT_RECORDED", "DAILY_SUPPORT_PAID", "DAILY_SUPPORT_REMINDER", "SUPPORT_PAYMENT_REMINDER":
            return business ? .supportPayments : .list
        case "FUND_WEEK_ACTIVATED", "SUPPORTED_OPPORTUNITIES":
            return .opportunities
        case "WORKER_ABSENCE", "WAGE_REMINDER_1D", "WAGE_UNPAID_1D", "PAYEE_WALLET_CHANGED":
            if relatedModel == "Assignment", let id { return .assignment(id) }
            return .list
        case "PASSWORD_CHANGED", "WAGE_WALLET_CHANGED":
            return .account
        default:
            break
        }
        // Older servers send no type: the related object decides, as before.
        if relatedModel == "SupportPayment" { return business ? .supportPayments : .list }
        if relatedModel == "JobListing", let id { return business ? .jobApplicants(id) : .job(id) }
        return .list
    }
}
