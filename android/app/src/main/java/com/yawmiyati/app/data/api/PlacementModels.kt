package com.yawmiyati.app.data.api

import com.google.gson.annotations.SerializedName

/**
 * «فرص العمل الممتدة» (placements, docs/PLACEMENTS.md): the JSON of backend placements/placing.py, periods.py,
 * absence.py, ending.py, extensions.py and api.py. Same shapes as iOS PlacementModels.swift. Amounts are agorot with
 * the server's Arabic display next to them. Everything here exists only while the server's rules carry `placements`.
 */

/** The `placements` object of GET app/rules/ (exists only while PLACEMENTS_ENABLED). */
data class PlacementsRules(
    val lists: Map<String, List<RuleOption>>? = null,
    /** Mixed: pay_period is a string, the day counts are numbers. */
    val defaults: Map<String, Any>? = null,
    val texts: Map<String, String>? = null,
) {
    fun defaultInt(key: String): Int? = (defaults?.get(key) as? Number)?.toInt()
    fun defaultText(key: String): String? = defaults?.get(key) as? String
    fun options(kind: String): List<Pair<String, String>> = lists?.get(kind).orEmpty().map { it.value to it.label }
    fun label(kind: String, value: String?): String = lists?.get(kind)?.firstOrNull { it.value == value }?.label ?: value.orEmpty()
    fun text(key: String, builtIn: String): String = texts?.get(key)?.takeIf { it.isNotEmpty() } ?: builtIn
    /** Longest extension in one request, from the server (14 when it does not say). */
    val maxExtensionDays: Int get() = defaultInt("max_extension_days") ?: 14
}

data class MonthlyEstimate(val amount: Long, val display: String, val label: String)

data class PlacementResponse(
    val id: Int,
    @SerializedName("programme_id") val programmeId: Int,
    @SerializedName("programme_name") val programmeName: String = "",
    @SerializedName("business_id") val businessId: Int,
    @SerializedName("business_name") val businessName: String = "",
    val title: String,
    val description: String = "",
    val speciality: String? = null,
    @SerializedName("speciality_display") val specialityDisplay: String = "",
    val category: String = "",
    @SerializedName("location_address") val locationAddress: String = "",
    @SerializedName("location_city") val locationCity: String = "",
    @SerializedName("start_date") val startDate: String,
    @SerializedName("end_date") val endDate: String,
    @SerializedName("working_weekdays") val workingWeekdays: List<Int> = emptyList(),
    @SerializedName("start_time") val startTime: String,
    @SerializedName("end_time") val endTime: String,
    @SerializedName("daily_hours") val dailyHours: String? = null,
    @SerializedName("daily_wage") val dailyWage: Long,
    @SerializedName("daily_wage_display") val dailyWageDisplay: String = "",
    @SerializedName("monthly_estimate") val monthlyEstimate: MonthlyEstimate? = null,
    @SerializedName("seat_count") val seatCount: Int = 1,
    @SerializedName("seats_held") val seatsHeld: Int = 0,
    val status: String,
    @SerializedName("status_display") val statusDisplay: String = "",
    @SerializedName("pay_period") val payPeriod: String = "MONTH",
    @SerializedName("pay_grace_days") val payGraceDays: Int = 3,
    @SerializedName("kind_display") val kindDisplay: String = "فرصة عمل ممتدة",
    /** The worker's own, when the viewer is a worker. */
    @SerializedName("my_application") val myApplication: PlacementApplicationResponse? = null,
    @SerializedName("my_seat") val mySeat: SeatResponse? = null,
)

data class PlacementApplicationResponse(
    val id: Int,
    @SerializedName("placement_id") val placementId: Int,
    @SerializedName("worker_id") val workerId: String = "",
    @SerializedName("worker_name") val workerName: String = "",
    val status: String,
    @SerializedName("status_display") val statusDisplay: String = "",
    @SerializedName("cover_note") val coverNote: String = "",
    @SerializedName("applied_at") val appliedAt: String = "",
    @SerializedName("seat_id") val seatId: Int? = null,
)

data class AbsenceResponse(
    val id: Int,
    @SerializedName("seat_id") val seatId: Int,
    @SerializedName("work_date") val workDate: String,
    val excused: Boolean = false,
    @SerializedName("excuse_kind") val excuseKind: String? = null,
    @SerializedName("excuse_kind_display") val excuseKindDisplay: String = "",
    @SerializedName("excuse_note") val excuseNote: String = "",
)

/** One generated day of a seat (placements/seats/{id}/days/). */
data class SeatDayResponse(
    @SerializedName("work_date") val workDate: String,
    @SerializedName("job_id") val jobId: String,
    @SerializedName("assignment_id") val assignmentId: String,
    @SerializedName("assignment_status") val assignmentStatus: String = "",
    /** UPCOMING, ATTENDED, DONE, RECORDED, VERIFIED, ABSENT, EXCUSED */
    val state: String,
    @SerializedName("state_display") val stateDisplay: String = "",
    @SerializedName("wage_due_date") val wageDueDate: String? = null,
    val absence: AbsenceResponse? = null,
)

data class SeatResponse(
    val id: Int,
    @SerializedName("placement_id") val placementId: Int,
    @SerializedName("placement_title") val placementTitle: String = "",
    @SerializedName("worker_id") val workerId: String = "",
    @SerializedName("worker_name") val workerName: String = "",
    /** OFFERED, ACCEPTED, ACTIVE, PAUSED_UNPAID, WITHDRAWN, TERMINATED, COMPLETED */
    val status: String,
    @SerializedName("status_display") val statusDisplay: String = "",
    @SerializedName("offered_at") val offeredAt: String? = null,
    @SerializedName("accepted_at") val acceptedAt: String? = null,
    @SerializedName("ended_at") val endedAt: String? = null,
    @SerializedName("end_reason") val endReason: String = "",
    @SerializedName("terms_snapshot") val termsSnapshot: Map<String, Any>? = null,
    @SerializedName("payee_wallet_last4") val payeeWalletLast4: String = "",
    @SerializedName("payee_wallet_provider") val payeeWalletProvider: String = "",
    @SerializedName("days_generated") val daysGenerated: Int = 0,
    @SerializedName("days_absent") val daysAbsent: Int = 0,
    @SerializedName("days_excused") val daysExcused: Int = 0,
    val days: List<SeatDayResponse>? = null,
)

data class SeatDaysResponse(
    @SerializedName("seat_id") val seatId: Int,
    val status: String,
    val days: List<SeatDayResponse> = emptyList(),
    @SerializedName("next_working_day") val nextWorkingDay: String? = null,
)

data class TerminationRequestResponse(
    val id: Int,
    @SerializedName("seat_id") val seatId: Int,
    val status: String,
    @SerializedName("status_display") val statusDisplay: String = "",
    val reason: String = "",
    @SerializedName("absent_days") val absentDays: List<String> = emptyList(),
    @SerializedName("created_at") val createdAt: String = "",
    @SerializedName("decided_at") val decidedAt: String? = null,
    @SerializedName("decision_note") val decisionNote: String = "",
)

data class SeatAbsencesResponse(
    @SerializedName("seat_id") val seatId: Int,
    val status: String,
    val absences: List<AbsenceResponse> = emptyList(),
    @SerializedName("unexcused_streak") val unexcusedStreak: List<String> = emptyList(),
    @SerializedName("absence_threshold_days") val absenceThresholdDays: Int = 3,
    @SerializedName("may_request_termination") val mayRequestTermination: Boolean = false,
    @SerializedName("end_reason") val endReason: String = "",
    @SerializedName("termination_requests") val terminationRequests: List<TerminationRequestResponse> = emptyList(),
)

data class DisputeSummary(
    val id: String,
    val category: String,
    @SerializedName("category_display") val categoryDisplay: String = "",
    val status: String,
    @SerializedName("status_display") val statusDisplay: String = "",
    /** verified / rejected once settled. */
    val outcome: String? = null,
)

data class PeriodPayDayResponse(
    @SerializedName("work_date") val workDate: String,
    @SerializedName("wage_id") val wageId: String? = null,
    val amount: Long,
    @SerializedName("amount_display") val amountDisplay: String = "",
    @SerializedName("wage_status") val wageStatus: String = "",
    @SerializedName("wage_status_display") val wageStatusDisplay: String = "",
    @SerializedName("proof_level") val proofLevel: String = "",
    val dispute: DisputeSummary? = null,
)

data class ExtensionRequestResponse(
    val id: Int,
    @SerializedName("period_pay_id") val periodPayId: Int,
    @SerializedName("reason_kind") val reasonKind: String,
    @SerializedName("reason_display") val reasonDisplay: String = "",
    val technical: Boolean = false,
    val note: String = "",
    @SerializedName("from_due_date") val fromDueDate: String,
    @SerializedName("requested_until") val requestedUntil: String,
    @SerializedName("days_requested") val daysRequested: Int = 0,
    /** PENDING, APPROVED, REFUSED, REROUTED */
    val status: String,
    @SerializedName("status_display") val statusDisplay: String = "",
    @SerializedName("decider_display") val deciderDisplay: String = "",
    /** WATHB or INSTITUTION once decided. */
    @SerializedName("decided_as") val decidedAs: String? = null,
    @SerializedName("decided_as_display") val decidedAsDisplay: String = "",
    @SerializedName("decided_at") val decidedAt: String? = null,
    @SerializedName("decision_note") val decisionNote: String = "",
    @SerializedName("effective_due_date") val effectiveDueDate: String? = null,
    @SerializedName("max_extension_days") val maxExtensionDays: Int = 14,
)

data class PeriodPayResponse(
    val id: Int,
    @SerializedName("seat_id") val seatId: Int,
    @SerializedName("placement_id") val placementId: Int,
    @SerializedName("placement_title") val placementTitle: String = "",
    @SerializedName("business_name") val businessName: String = "",
    @SerializedName("worker_id") val workerId: String = "",
    @SerializedName("period_start") val periodStart: String,
    @SerializedName("period_end") val periodEnd: String,
    @SerializedName("period_display") val periodDisplay: String = "",
    @SerializedName("days_count") val daysCount: Int = 0,
    @SerializedName("total_amount") val totalAmount: Long,
    @SerializedName("total_amount_display") val totalAmountDisplay: String = "",
    @SerializedName("due_date") val dueDate: String,
    @SerializedName("effective_due_date") val effectiveDueDate: String,
    /** OPEN, DUE, DECLARED, AWAITING_ACK, VERIFIED, DISPUTED, LATE */
    val status: String,
    @SerializedName("status_display") val statusDisplay: String = "",
    @SerializedName("declared_at") val declaredAt: String? = null,
    @SerializedName("transaction_reference") val transactionReference: String = "",
    @SerializedName("late_since") val lateSince: String? = null,
    @SerializedName("payee_wallet_last4") val payeeWalletLast4: String = "",
    @SerializedName("payee_wallet_provider") val payeeWalletProvider: String = "",
    /** The server's plain sentence while the pay is late; "" otherwise. */
    @SerializedName("late_message") val lateMessage: String = "",
    @SerializedName("report_hint") val reportHint: String = "",
    val days: List<PeriodPayDayResponse>? = null,
    @SerializedName("extension_request") val extensionRequest: ExtensionRequestResponse? = null,
) {
    val isLate: Boolean get() = status == "LATE"
    val awaitsWorker: Boolean get() = status == "AWAITING_ACK"
    /** The host may record the transfer (and ask for an extension while not yet declared). */
    val payable: Boolean get() = status == "DUE" || status == "LATE"
    /** Only a closed period that is due and unpaid (the server refuses a running one with «لا يُطلب التمديد قبل إغلاق الفترة»). */
    val canAskExtension: Boolean get() = status == "DUE" && extensionRequest == null
}

// ── the worker's qualification (section 7) ────────────────────────────────────

data class ConsentStateResponse(
    val given: Boolean = false,
    @SerializedName("recorded_at") val recordedAt: String? = null,
    @SerializedName("text_version") val textVersion: Int = 1,
    val text: String = "",
)

data class TrustResponse(
    val declared: Boolean = true,
    @SerializedName("document_checked") val documentChecked: List<Map<String, Any>> = emptyList(),
    @SerializedName("proven_by_work_days") val provenByWorkDays: Int = 0,
    val labels: Map<String, String> = emptyMap(),
)

data class QualificationResponse(
    @SerializedName("education_level") val educationLevel: String = "NONE",
    @SerializedName("education_level_display") val educationLevelDisplay: String = "",
    val speciality: String? = null,
    @SerializedName("speciality_display") val specialityDisplay: String = "",
    @SerializedName("graduation_year") val graduationYear: Int? = null,
    @SerializedName("years_experience") val yearsExperience: Int? = null,
    @SerializedName("syndicate_name") val syndicateName: String = "",
    @SerializedName("syndicate_number") val syndicateNumber: String = "",
    @SerializedName("reference_name") val referenceName: String = "",
    @SerializedName("reference_phone") val referencePhone: String = "",
    /** False while QUALIFICATION_DOCUMENTS_ENABLED is off: no upload is shown. */
    @SerializedName("documents_enabled") val documentsEnabled: Boolean = false,
    val consents: Map<String, ConsentStateResponse> = emptyMap(),
    val trust: TrustResponse? = null,
    val lists: Map<String, List<RuleOption>> = emptyMap(),
)

// ── requests ────────────────────────────────────────────────────────────────────

data class PlacementCreateRequest(
    val title: String,
    val description: String = "",
    val speciality: String? = null,
    val category: String? = null,
    @SerializedName("location_address") val locationAddress: String = "",
    @SerializedName("location_city") val locationCity: String = "",
    @SerializedName("start_date") val startDate: String,
    @SerializedName("end_date") val endDate: String,
    @SerializedName("working_weekdays") val workingWeekdays: List<Int>,
    @SerializedName("start_time") val startTime: String,
    @SerializedName("end_time") val endTime: String,
    /** Agorot. */
    @SerializedName("daily_wage") val dailyWage: Long,
    @SerializedName("seat_count") val seatCount: Int = 1,
)

data class ExcuseRequest(val kind: String, val note: String = "")
data class DeclarePeriodRequest(@SerializedName("transaction_reference") val transactionReference: String)
data class ConfirmPeriodRequest(val password: String? = null)
data class ReportPeriodRequest(val category: String = "PAYMENT_NOT_RECEIVED", val description: String = "")
data class SettlePeriodRequest(val action: String, @SerializedName("review_notes") val reviewNotes: String)
data class ExtensionRequestBody(
    @SerializedName("reason_kind") val reasonKind: String,
    @SerializedName("requested_until") val requestedUntil: String,
    val note: String = "",
)
data class QualificationUpdateRequest(
    @SerializedName("education_level") val educationLevel: String,
    val speciality: String?,
    @SerializedName("graduation_year") val graduationYear: Int?,
    @SerializedName("years_experience") val yearsExperience: Int?,
    @SerializedName("syndicate_name") val syndicateName: String,
    @SerializedName("syndicate_number") val syndicateNumber: String,
    @SerializedName("reference_name") val referenceName: String,
    @SerializedName("reference_phone") val referencePhone: String,
)
data class ConsentBody(val kind: String, val given: Boolean)
