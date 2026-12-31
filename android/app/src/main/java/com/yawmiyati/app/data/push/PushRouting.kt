package com.yawmiyati.app.data.push

import com.yawmiyati.app.navigation.Screen

/**
 * What a tapped notification carries: from a push (the server's data payload, delivered as intent extras)
 * or from the in-app list. [type] is the notification_type; null from older servers' pushes.
 */
data class PushTarget(val relatedModel: String, val relatedId: String, val type: String? = null)

/** A tab of the worker's or the business's home screen. */
enum class HomeTab { JOBS, MY_WORK, ACCOUNT }

/** Where a tapped notification leads. */
sealed interface NotificationDestination {
    /** A screen of the nav graph. */
    data class Route(val route: String) : NotificationDestination
    /** A tab of the home screen (the jobs list, «شغلي», «حسابي»). */
    data class Home(val tab: HomeTab) : NotificationDestination
}

object PushRouting {
    const val EXTRA_MODEL = "related_model"
    const val EXTRA_ID = "related_id"
    /** The push data key for notification_type (notifications/push.py). */
    const val EXTRA_TYPE = "type"

    /** Every notification_type the server sends (notifications/models.py NotificationType). */
    val KNOWN_TYPES: Set<String> = setOf(
        "APPLICATION_ACCEPTED", "APPLICATION_REJECTED", "JOB_OFFER", "ATTENDANCE_DISPUTED",
        "COMPLETION_CONFIRMED", "COMPLETION_DISPUTED", "WAGE_DUE", "PAYMENT_DECLARED", "PAYMENT_VERIFIED",
        "PAYMENT_REJECTED", "DISPUTE_STATUS_CHANGED", "FUNDING_APPROVED", "FUNDING_REJECTED", "JOB_CANCELLED",
        "ASSIGNMENT_CANCELLED", "ATTENDANCE_SUBMITTED", "COMPLETION_SUBMITTED", "WAGE_REMINDER_1D",
        "WAGE_REMINDER_3D", "WAGE_UNPAID_1D", "WAGE_UNPAID_3D", "ATTENDANCE_AUTO_CONFIRMED",
        "COMPLETION_AUTO_CONFIRMED", "JOB_CREATED_BY_ADMIN", "JOB_PUBLISHED_BY_ADMIN", "ADMIN_ANNOUNCEMENT",
        "SUPPORT_PAYMENT_RECORDED", "FUND_WEEK_ACTIVATED", "SUPPORTED_OPPORTUNITIES", "DAILY_SUPPORT_PAID",
        "WORKER_ABSENCE", "SMS_ALERT", "PASSWORD_CHANGED", "DAILY_SUPPORT_NOT_RECEIVED",
        "WAGE_WALLET_CHANGED", "PAYEE_WALLET_CHANGED", "DAILY_SUPPORT_REMINDER", "SUPPORT_PAYMENT_REMINDER",
        "RESERVE_REQUEST", "RESERVE_SEAT_FUNDED", "RESERVE_SEAT_LOST", "RESERVE_WEEK_NOT_RUNNING", "RESERVE_TOPUP",
        "RESERVE_REFUND", "RESERVE_SHORT", "APPLICANT_DECIDED_BY_ADMIN",
    )

    private val SUPPORT_PAYMENT_TYPES = setOf(
        "SUPPORT_PAYMENT_RECORDED", "DAILY_SUPPORT_PAID", "DAILY_SUPPORT_REMINDER", "SUPPORT_PAYMENT_REMINDER",
    )
    private val OPPORTUNITY_TYPES = setOf("FUND_WEEK_ACTIVATED", "SUPPORTED_OPPORTUNITIES")
    /** «الرصيد المحجوز» (business). RESERVE_SHORT is for the admins. */
    private val RESERVE_TYPES = setOf(
        "RESERVE_REQUEST", "RESERVE_SEAT_FUNDED", "RESERVE_SEAT_LOST", "RESERVE_WEEK_NOT_RUNNING", "RESERVE_TOPUP",
        "RESERVE_REFUND",
    )
    private val ASSIGNMENT_TYPES = setOf("WORKER_ABSENCE", "WAGE_REMINDER_1D", "WAGE_UNPAID_1D", "PAYEE_WALLET_CHANGED")
    /** The worker's own settings («محفظة استلام الأجر» is in the account). */
    private val ACCOUNT_TYPES = setOf("PASSWORD_CHANGED", "WAGE_WALLET_CHANGED")
    /** The placement objects (docs/PLACEMENTS.md): their notifications reuse the existing types. */
    private val PLACEMENT_MODELS = setOf("Placement", "PlacementApplication", "PlacementSeat", "PeriodPay", "PayExtensionRequest")

    /** The notifications list of this role. */
    fun notificationsRoute(role: String?): String? = when (role) {
        "WORKER" -> Screen.WorkerNotifications.route
        "BUSINESS" -> Screen.BusinessNotifications.route
        "ADMIN" -> Screen.AdminVerification.route
        else -> null
    }

    /**
     * Where a tapped notification (push or in-app list) leads for this role: first by notification_type,
     * then, for the other known types (and older pushes without a type), by the related object.
     * An unknown type opens the notifications list. Null when nobody is signed in.
     */
    fun destinationFor(role: String?, target: PushTarget): NotificationDestination? {
        if (role != "WORKER" && role != "BUSINESS") return notificationsRoute(role)?.let { NotificationDestination.Route(it) }
        val notifications = NotificationDestination.Route(notificationsRoute(role)!!)
        val type = target.type?.takeIf { it.isNotBlank() }
        val model = target.relatedModel
        val id = target.relatedId
        return when {
            model in PLACEMENT_MODELS -> placement(role, model, id) ?: notifications
            type == null -> byRelated(role, model, id) ?: notifications
            type !in KNOWN_TYPES -> notifications
            type in SUPPORT_PAYMENT_TYPES ->
                if (role == "BUSINESS") NotificationDestination.Route(Screen.SupportPayments.route) else notifications
            type in OPPORTUNITY_TYPES -> NotificationDestination.Home(HomeTab.JOBS)
            type in RESERVE_TYPES ->
                if (role == "BUSINESS") NotificationDestination.Route(Screen.ReserveBalance.route) else notifications
            type in ASSIGNMENT_TYPES -> assignmentOrWage(role, model, id) ?: notifications
            type in ACCOUNT_TYPES -> NotificationDestination.Home(HomeTab.ACCOUNT)
            else -> byRelated(role, model, id) ?: notifications
        }
    }

    /**
     * A placement notification: the placement or the seat opens; a period's pay opens its transfer screen for the
     * host and «شغلي» for the worker (the period is confirmed from the seat); an extension request likewise.
     */
    private fun placement(role: String, model: String, id: String): NotificationDestination? {
        val numeric = id.toIntOrNull() ?: return null
        return when (model) {
            "Placement", "PlacementApplication" -> NotificationDestination.Route(
                if (role == "WORKER") Screen.PlacementDetail.createRoute(numeric) else Screen.HostPlacement.createRoute(numeric))
            "PlacementSeat" -> NotificationDestination.Route(
                if (role == "WORKER") Screen.Seat.createRoute(numeric) else Screen.HostSeat.createRoute(numeric))
            "PeriodPay" -> if (role == "WORKER") NotificationDestination.Home(HomeTab.MY_WORK)
                           else NotificationDestination.Route(Screen.PeriodPay.createRoute(numeric))
            "PayExtensionRequest" -> if (role == "WORKER") NotificationDestination.Home(HomeTab.MY_WORK) else null
            else -> null
        }
    }

    /** The related assignment's details, or the related wage. */
    private fun assignmentOrWage(role: String, model: String, id: String): NotificationDestination? {
        if (id.isBlank()) return null
        return when {
            model == "Assignment" && role == "WORKER" ->
                NotificationDestination.Route(Screen.WorkerAssignmentById.createRoute(id))
            model == "Assignment" && role == "BUSINESS" ->
                NotificationDestination.Route(Screen.BusinessAssignmentById.createRoute(id))
            model == "WageObligation" && role == "BUSINESS" ->
                NotificationDestination.Route(Screen.WagePayment.createRoute(id))
            // A worker's wages are under «شغلي».
            model == "WageObligation" && role == "WORKER" -> NotificationDestination.Home(HomeTab.MY_WORK)
            else -> null
        }
    }

    /** The routes by related object (before notification types were used); null for the notifications list. */
    private fun byRelated(role: String, model: String, id: String): NotificationDestination? {
        val route = when (role) {
            "WORKER" -> when {
                model == "JobListing" && id.isNotBlank() -> Screen.JobDetail.createRoute(id)
                else -> null
            }
            else -> when {
                // «دفعات الدعم» is a list: it opens with or without the payment's id.
                model == "SupportPayment" -> Screen.SupportPayments.route
                id.isBlank() -> null
                model == "JobListing" -> Screen.JobApplications.createRoute(id)
                model == "WageObligation" -> Screen.WagePayment.createRoute(id)
                else -> null
            }
        }
        return route?.let { NotificationDestination.Route(it) }
    }
}
