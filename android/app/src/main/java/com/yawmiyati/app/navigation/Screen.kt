package com.yawmiyati.app.navigation

sealed class Screen(val route: String) {
    object Login              : Screen("login")
    object Unlock             : Screen("unlock")
    object ChangePassword     : Screen("change_password")
    object Consent            : Screen("consent")
    object ConsentUpdate      : Screen("consent_update")
    object Register           : Screen("register")
    object ForgotPassword     : Screen("forgot_password")
    object WorkerHome         : Screen("worker_home")
    object WorkerProfile      : Screen("worker_profile")
    object WorkerApplications : Screen("worker_applications")
    object WorkerAssignments  : Screen("worker_assignments")
    object WorkerWages        : Screen("worker_wages")
    object BusinessHome       : Screen("business_home")
    object BusinessProfile    : Screen("business_profile")
    object JobCreate          : Screen("job_create")
    object BusinessWages      : Screen("business_wages")
    object AdminVerification  : Screen("admin_verification")
    object AdminWages         : Screen("admin_wages")
    object AdminDisputes      : Screen("admin_disputes")
    object WorkerNotifications     : Screen("worker_notifications")
    object BusinessNotifications   : Screen("business_notifications")
    object Blocked            : Screen("blocked")
    object SupportPayments    : Screen("support_payments")
    /** «الرصيد المحجوز» (business). */
    object ReserveBalance     : Screen("reserve_balance")
    object JobDetail          : Screen("job_detail/{jobId}") {
        fun createRoute(jobId: String) = "job_detail/$jobId"
    }
    object JobApplications    : Screen("job_applications/{jobId}") {
        fun createRoute(jobId: String) = "job_applications/$jobId"
    }
    object BusinessAssignment : Screen("business_assignment/{assignmentId}/{workerPhone}/{assignmentStatus}") {
        fun createRoute(assignmentId: String, workerPhone: String, assignmentStatus: String) =
            "business_assignment/$assignmentId/${workerPhone.replace("/", "%2F")}/$assignmentStatus"
    }
    object WagePayment : Screen("wage_payment/{wageId}") {
        fun createRoute(wageId: String) = "wage_payment/$wageId"
    }
    object WorkerAssignmentDetail : Screen("worker_assignment/{assignmentId}/{workerPhone}/{businessPhone}/{assignmentStatus}") {
        fun createRoute(assignmentId: String, workerPhone: String, businessPhone: String, assignmentStatus: String) =
            "worker_assignment/$assignmentId/${workerPhone.replace("/", "%2F")}/${businessPhone.replace("/", "%2F").replace("+", "%2B")}/$assignmentStatus"
    }
    /** An assignment opened by its id alone (from a notification): the screen loads the rest. */
    object WorkerAssignmentById : Screen("worker_assignment_by_id/{assignmentId}") {
        fun createRoute(assignmentId: String) = "worker_assignment_by_id/$assignmentId"
    }
    object BusinessAssignmentById : Screen("business_assignment_by_id/{assignmentId}") {
        fun createRoute(assignmentId: String) = "business_assignment_by_id/$assignmentId"
    }

    // ── «فرص العمل الممتدة» (docs/PLACEMENTS.md, section 14): reachable only through gated entry points ──
    /** One placement as the worker sees it (apply, the offer, the seat). */
    object PlacementDetail : Screen("placement/{placementId}") {
        fun createRoute(placementId: Int) = "placement/$placementId"
    }
    /** The worker's seat: the calendar of days, the excuses, the period pays, the withdrawal. */
    object Seat : Screen("placement_seat/{seatId}") {
        fun createRoute(seatId: Int) = "placement_seat/$seatId"
    }
    /** The host posts a placement inside its programme. */
    object PlacementCreate : Screen("placement_create")
    /** One placement as its host sees it: applicants, offers, seats. */
    object HostPlacement : Screen("host_placement/{placementId}") {
        fun createRoute(placementId: Int) = "host_placement/$placementId"
    }
    /** A seat as its host sees it: days to confirm, absences, termination request, the period pays. */
    object HostSeat : Screen("host_seat/{seatId}") {
        fun createRoute(seatId: Int) = "host_seat/$seatId"
    }
    /** One period's pay: the host's single transfer with one transaction number. */
    object PeriodPay : Screen("period_pay/{periodPayId}") {
        fun createRoute(periodPayId: Int) = "period_pay/$periodPayId"
    }
}
