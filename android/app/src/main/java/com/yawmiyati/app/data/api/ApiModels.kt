package com.yawmiyati.app.data.api

import com.google.gson.annotations.SerializedName

// ── Auth ──────────────────────────────────────────────────────────────────────

data class LoginRequest(
    val phone: String,
    val password: String
)

data class LoginResponse(
    val access: String,
    val refresh: String
)

data class RefreshRequest(val refresh: String)
data class RefreshResponse(val access: String, val refresh: String? = null)

data class DeleteAccountRequest(val password: String)

data class ConsentRequest(@SerializedName("consent_version") val consentVersion: Int)

data class RegisterWorkerRequest(
    val phone: String,
    val password: String,
    val role: String = "WORKER",
    @SerializedName("full_name") val fullName: String,
    @SerializedName("consent_version") val consentVersion: Int,
    /** From auth/phone/verify/ (purpose REGISTER, same phone); null is left out of the JSON. */
    @SerializedName("phone_token") val phoneToken: String? = null,
)

data class RegisterBusinessRequest(
    val phone: String,
    val password: String,
    val role: String = "BUSINESS",
    @SerializedName("legal_name") val legalName: String,
    @SerializedName("contact_name") val contactName: String,
    @SerializedName("contact_phone") val contactPhone: String,
    val email: String? = null,
    @SerializedName("consent_version") val consentVersion: Int,
    @SerializedName("phone_token") val phoneToken: String? = null,
)

// RegisterView returns {user, access, refresh} on 201
data class RegisterResponse(
    val user: UserResponse,
    val access: String,
    val refresh: String
)

data class UserResponse(
    val id: String,
    val email: String? = null,
    val phone: String,
    val role: String,
    @SerializedName("is_verified") val isVerified: Boolean,
    @SerializedName("date_joined") val dateJoined: String,
    /** An admin gave a temporary password; the user must choose a new one first. */
    @field:Required @SerializedName("must_change_password") val mustChangePassword: Boolean = false,
    /** The account must accept the current consent before anything else (ConsentGate). */
    @field:Required @SerializedName("consent_required") val consentRequired: Boolean = false,
    /** The account confirmed its phone with an SMS code («رقم مؤكَّد»). */
    @field:Required @SerializedName("phone_verified") val phoneVerified: Boolean = false
)

data class ChangePasswordRequest(
    @SerializedName("current_password") val currentPassword: String,
    @SerializedName("new_password") val newPassword: String
)

// ── SMS phone codes (auth/phone/…, auth/password/reset/) ─────────────────────

/** purpose: [PhoneCodePurpose.REGISTER] or [PhoneCodePurpose.RESET_PASSWORD]. */
data class SendPhoneCodeRequest(val phone: String, val purpose: String)

data class PhoneCodeSentResponse(
    val detail: String? = null,
    @SerializedName("resend_after") val resendAfter: Int? = null,
    @SerializedName("expires_in") val expiresIn: Int? = null,
)

data class VerifyPhoneCodeRequest(val phone: String, val purpose: String, val code: String)

data class PhoneTokenResponse(
    @SerializedName("phone_token") val phoneToken: String,
    @SerializedName("expires_in") val expiresIn: Int? = null,
)

data class MyPhoneCodeRequest(val code: String)

data class PasswordResetRequest(
    val phone: String,
    @SerializedName("phone_token") val phoneToken: String,
    @SerializedName("new_password") val newPassword: String,
)

data class DetailResponse(val detail: String? = null)

object PhoneCodePurpose {
    const val REGISTER = "REGISTER"
    const val RESET_PASSWORD = "RESET_PASSWORD"
}

data class TemporaryPasswordResponse(@SerializedName("temporary_password") val temporaryPassword: String)

// ── Jobs ──────────────────────────────────────────────────────────────────────

data class BusinessTrackRecord(
    val label: String,
    @SerializedName("total_paid_days") val totalPaidDays: Int,
    @SerializedName("on_time_days") val onTimeDays: Int,
)

// Matches JobListingSerializer fields exactly
data class JobListingResponse(
    val id: String,
    val title: String,
    val description: String,
    @SerializedName("business_name") val businessName: String,
    @SerializedName("business_verification_status") val businessVerificationStatus: String,
    @SerializedName("business_track_record") val businessTrackRecord: BusinessTrackRecord? = null,
    @SerializedName("location_city") val locationCity: String,
    @SerializedName("location_address") val locationAddress: String,
    @SerializedName("work_date") val workDate: String,
    @SerializedName("start_time") val startTime: String,
    @SerializedName("end_time") val endTime: String,
    @SerializedName("num_workers_needed") val numWorkersNeeded: Int,
    @SerializedName("required_skills") val requiredSkills: String,
    @SerializedName("wage_amount") val wageAmount: Long,
    @SerializedName("wage_currency") val wageCurrency: String,
    @SerializedName("wage_basis") val wageBasis: String,
    @SerializedName("wage_display") val wageDisplay: String,
    @SerializedName("payment_method") val paymentMethod: String,
    @SerializedName("attendance_requirements") val attendanceRequirements: String,
    @SerializedName("cancellation_policy") val cancellationPolicy: String,
    @SerializedName("additional_conditions") val additionalConditions: String,
    val category: String? = null,
    @SerializedName("is_new") val isNew: Boolean = false,
    @SerializedName("thumbnail_url") val thumbnailUrl: String? = null,
    val status: String,
    @SerializedName("is_funded") val isFunded: Boolean,
    @SerializedName("published_at") val publishedAt: String?,
    val version: Int,
    @SerializedName("created_at") val createdAt: String,
    /** «هذه الفرصة مدعومة من …» on an opportunity of an open programme; null otherwise or from older servers. */
    @SerializedName("programme_note") val programmeNote: String? = null,
    /** For its business and the admins: «مدعومة …» or «غير مدعومة: …» with the reason; null for others. */
    val support: JobSupport? = null,
) {
    /** The «مدعومة» label to show, or null when the server sent none (or only blanks). */
    val supportedNote: String? get() = programmeNote?.trim()?.takeIf { it.isNotEmpty() }
}

data class JobSupport(
    val supported: Boolean = false,
    val text: String = "",
)

// ── Worker profile ────────────────────────────────────────────────────────────

data class WorkerProfileResponse(
    val id: Int,
    val phone: String,
    val email: String? = null,
    @SerializedName("is_verified") val isVerified: Boolean,
    @SerializedName("full_name") val fullName: String,
    @SerializedName("location_city") val locationCity: String,
    @SerializedName("location_region") val locationRegion: String,
    val skills: String,
    @SerializedName("experience_summary") val experienceSummary: String,
    @SerializedName("is_available") val isAvailable: Boolean,
)

data class WorkerProfileUpdateRequest(
    @SerializedName("full_name") val fullName: String? = null,
    @SerializedName("location_city") val locationCity: String? = null,
    @SerializedName("location_region") val locationRegion: String? = null,
    @SerializedName("is_available") val isAvailable: Boolean? = null,
)

data class BusinessProfileResponse(
    val id: String,
    val phone: String,
    val email: String? = null,
    @SerializedName("legal_name") val legalName: String,
    @SerializedName("trade_name") val tradeName: String,
    @SerializedName("registration_number") val registrationNumber: String,
    @SerializedName("location_address") val locationAddress: String,
    @SerializedName("location_city") val locationCity: String,
    @SerializedName("contact_name") val contactName: String,
    @SerializedName("contact_phone") val contactPhone: String,
    @SerializedName("verification_status") val verificationStatus: String,
    // The business's Jawwal Pay wallet (E.164); null/blank when not linked.
    @SerializedName("jawwal_pay_wallet") val jawwalPayWallet: String? = null,
)

data class BusinessProfileUpdateRequest(
    @SerializedName("legal_name") val legalName: String? = null,
    @SerializedName("trade_name") val tradeName: String? = null,
    @SerializedName("location_address") val locationAddress: String? = null,
    @SerializedName("location_city") val locationCity: String? = null,
    @SerializedName("contact_name") val contactName: String? = null,
    @SerializedName("contact_phone") val contactPhone: String? = null,
    @SerializedName("jawwal_pay_wallet") val jawwalPayWallet: String? = null,
)

// Matches JobListingCreateSerializer — wage_amount in minor units (agorot/cents)
data class JobCreateRequest(
    val title: String,
    val description: String,
    @SerializedName("location_address") val locationAddress: String,
    @SerializedName("location_city") val locationCity: String,
    @SerializedName("work_date") val workDate: String,          // YYYY-MM-DD
    @SerializedName("start_time") val startTime: String,        // HH:MM
    @SerializedName("end_time") val endTime: String,            // HH:MM
    @SerializedName("num_workers_needed") val numWorkersNeeded: Int,
    @SerializedName("wage_amount") val wageAmount: Long,        // minor units
    @SerializedName("wage_currency") val wageCurrency: String = "ILS",
    @SerializedName("wage_basis") val wageBasis: String = "PER_DAY",
    @SerializedName("required_skills") val requiredSkills: String = "",
    @SerializedName("attendance_requirements") val attendanceRequirements: String = "",
    @SerializedName("cancellation_policy") val cancellationPolicy: String = "",
    @SerializedName("additional_conditions") val additionalConditions: String = "",
    @SerializedName("is_funded") val isFunded: Boolean = false,
    /** The sector, from the server's list; null (left out) and the server takes the business's own. */
    val category: String? = null,
)

/** A sector as the server lists it (jobs/categories/): the apps never write the list. */
data class SectorResponse(val value: String, val label: String, val default: Boolean = false)

// Sent when a worker applies to a job; cover_note is optional
data class ApplyRequest(
    @SerializedName("cover_note") val coverNote: String = ""
)

// Matches JobApplicationSerializer (assignment_id is null until job is offered)
data class JobApplicationResponse(
    val id: String,
    val job: String,
    @SerializedName("job_title") val jobTitle: String,
    @SerializedName("worker_name") val workerName: String? = null,
    @SerializedName("worker_phone") val workerPhone: String? = null,
    @SerializedName("worker_is_verified") val workerIsVerified: Boolean = false,
    val status: String,
    @SerializedName("cover_note") val coverNote: String,
    @SerializedName("applied_at") val appliedAt: String,
    @SerializedName("reviewed_at") val reviewedAt: String?,
    @SerializedName("assignment_id") val assignmentId: String? = null,
    @SerializedName("assignment_status") val assignmentStatus: String? = null,
)

// ── Generic ──────────────────────────────────────────────────────────────────

data class PaginatedResponse<T>(
    val count: Int,
    val next: String?,
    val previous: String?,
    val results: List<T>
)

data class ApiError(
    val detail: String?,
    val error: String?,
    val fields: Map<String, List<String>>?,
    val nonFieldErrors: List<String>? = null
)

// ── Admin ─────────────────────────────────────────────────────────────────────

// Matches AdminBusinessProfileSerializer
data class AdminBusinessProfile(
    val id: Int,
    @SerializedName("user_id") val userId: String,
    val email: String? = null,
    @SerializedName("legal_name") val legalName: String,
    @SerializedName("trade_name") val tradeName: String? = null,
    @SerializedName("registration_number") val registrationNumber: String? = null,
    @SerializedName("location_address") val locationAddress: String? = null,
    @SerializedName("location_city") val locationCity: String? = null,
    @SerializedName("contact_name") val contactName: String,
    @SerializedName("contact_phone") val contactPhone: String,
    @SerializedName("verification_status") val verificationStatus: String,
    @SerializedName("verified_at") val verifiedAt: String? = null,
    @SerializedName("suspension_reason") val suspensionReason: String? = null,
    /** For institution programmes; set by the admin only. */
    val category: String? = null,
    val capacity: Int? = null,
    /** The donor portal may show the business's name. */
    @SerializedName("public_name_consent") val publicNameConsent: Boolean? = null,
    /** «محفظة استلام الدعم»: where the Wathb Fund pays the business its daily share (admins only). */
    @SerializedName("support_wallet") val supportWallet: String? = null,
    @SerializedName("support_wallet_provider") val supportWalletProvider: String? = null,
)

data class AdminVerifyRequest(
    val action: String,   // "approve", "reject", or "suspend"
    val reason: String = ""
)

// Matches AdminWorkerProfileSerializer
data class AdminWorkerProfile(
    val id: Int,
    @SerializedName("user_id") val userId: String,
    val phone: String,
    val email: String? = null,
    @SerializedName("is_verified") val isVerified: Boolean,
    @SerializedName("full_name") val fullName: String,
    @SerializedName("location_city") val locationCity: String = "",
    @SerializedName("location_region") val locationRegion: String = "",
)

data class AdminWorkerActionRequest(
    val action: String,   // "verify" or "suspend"
)

// Matches _compute_pilot_summary() in reporting/views.py
data class AdminPublishRequest(
    @SerializedName("expected_version") val expectedVersion: Int,
    val reason: String = ""
)

// ── Assignments ───────────────────────────────────────────────────────────────

// Matches AssignmentSerializer
data class AssignmentResponse(
    val id: String,
    val job: String,
    @SerializedName("job_title") val jobTitle: String,
    @SerializedName("worker_phone") val workerPhone: String,
    @SerializedName("business_name") val businessName: String,
    // Normalized E.164 phone of the business user, ready for tel: and wa.me links.
    @SerializedName("business_phone") val businessPhone: String? = null,
    // Live job terms — populated on every response for pre-acceptance review
    @SerializedName("job_work_date") val jobWorkDate: String? = null,
    @SerializedName("job_start_time") val jobStartTime: String? = null,
    @SerializedName("job_end_time") val jobEndTime: String? = null,
    @SerializedName("job_location_city") val jobLocationCity: String? = null,
    @SerializedName("job_location_address") val jobLocationAddress: String? = null,
    @SerializedName("job_wage_amount") val jobWageAmount: Long? = null,
    @SerializedName("job_wage_currency") val jobWageCurrency: String? = null,
    @SerializedName("job_wage_basis") val jobWageBasis: String? = null,
    @SerializedName("job_payment_method") val jobPaymentMethod: String? = null,
    val status: String,
    // Populated by backend on accept; null on OFFERED/DECLINED
    @SerializedName("terms_snapshot") val termsSnapshot: Map<String, Any>? = null,
    @SerializedName("offered_at") val offeredAt: String?,
    @SerializedName("accepted_at") val acceptedAt: String?,
    @SerializedName("cancelled_at") val cancelledAt: String?,
    @SerializedName("cancellation_reason") val cancellationReason: String,
    @SerializedName("wage_obligation_id") val wageObligationId: String? = null,
    // The wage's status (DUE, AWAITING_ACK, VERIFIED_PAID, …). Null from older servers.
    @SerializedName("wage_status") val wageStatus: String? = null,
    // On an offer: terms the business changed since the worker applied. Null from older servers.
    @SerializedName("changed_terms") val changedTerms: List<String>? = null,
    // SUBMITTED / CONFIRMED / DISPUTED, or null before anyone recorded completion.
    @SerializedName("completion_status") val completionStatus: String? = null,
    // True when the worker pressed «أتممت يوم عملي واطلب أجري».
    @SerializedName("completion_requested_by_worker") val completionRequestedByWorker: Boolean? = null,
    /** A generated day of a placement seat (docs/PLACEMENTS.md); sent only while the server's placements are on. */
    @SerializedName("placement_seat_id") val placementSeatId: Int? = null,
    /** «أتممت يوم عملي» on a placement day, «أتممت يوم عملي واطلب أجري» on an ordinary one; null from older servers. */
    @SerializedName("completion_label") val completionLabel: String? = null,
    /** A placement day's state as the seat calendar shows it (UPCOMING, ATTENDED, DONE, RECORDED, VERIFIED, ABSENT, EXCUSED). */
    val placements: PlacementDayInfo? = null,
)

/** The `placements` object of a generated day's assignment JSON (docs/PLACEMENTS.md, section 9). */
data class PlacementDayInfo(
    val state: String,
    @SerializedName("state_display") val stateDisplay: String,
)

// Sent by business when acting on a job application
data class ApplicationActionRequest(
    val action: String   // "offer" or "reject"
)

// ── Attendance ────────────────────────────────────────────────────────────────

// Matches AttendanceRecordSerializer
data class AttendanceResponse(
    val id: String,
    val assignment: String,
    @SerializedName("submitted_by_phone") val submittedByPhone: String,
    @SerializedName("submitted_at") val submittedAt: String,
    @SerializedName("work_date") val workDate: String,
    @SerializedName("check_in_time") val checkInTime: String?,
    @SerializedName("check_out_time") val checkOutTime: String?,
    val notes: String,
    val status: String,
    @SerializedName("confirmed_at") val confirmedAt: String?
)

data class AttendanceSubmitRequest(
    @SerializedName("work_date") val workDate: String,
    @SerializedName("check_in_time") val checkInTime: String? = null,
    @SerializedName("check_out_time") val checkOutTime: String? = null,
    val notes: String = ""
)

// ── Completion ────────────────────────────────────────────────────────────────

// Matches CompletionRecordSerializer
data class CompletionResponse(
    val id: String,
    val assignment: String,
    @SerializedName("submitted_by_phone") val submittedByPhone: String,
    @SerializedName("submitted_at") val submittedAt: String,
    @SerializedName("hours_worked") val hoursWorked: String?,
    val notes: String,
    val status: String,
    @SerializedName("confirmed_at") val confirmedAt: String?
)

/** Business «لم يتم العمل»: category WORKER_NO_SHOW or WORK_INCOMPLETE is required by the server. */
data class CompletionDisputeRequest(
    val category: String? = null,
    val description: String = ""
)

data class CompletionSubmitRequest(
    @SerializedName("hours_worked") val hoursWorked: String? = null,
    val notes: String = ""
)

// ── Wages ─────────────────────────────────────────────────────────────────────

// Matches WageObligationSerializer (includes nested declarations)
data class WageObligationResponse(
    val id: String,
    val assignment: String,
    @SerializedName("worker_phone") val workerPhone: String,
    @SerializedName("worker_name") val workerName: String? = null,
    @SerializedName("job_title") val jobTitle: String,
    @SerializedName("business_name") val businessName: String? = null,
    @SerializedName("business_phone") val businessPhone: String? = null,
    val amount: Long,
    val currency: String,
    @SerializedName("amount_display") val amountDisplay: String,
    @SerializedName("due_date") val dueDate: String,
    val status: String,
    @SerializedName("created_at") val createdAt: String,
    val declarations: List<PaymentDeclarationResponse> = emptyList(),
    /** A supported day under «الرصيد المحجوز»: Wathb pays the full wage. Absent from older servers. */
    @SerializedName("paid_by_wathb") val paidByWathb: Boolean? = null,
    /** The line to show on a wage Wathb pays, from the server. */
    @SerializedName("payer_note") val payerNote: String? = null,
)

// Matches PaymentDeclarationSerializer
data class PaymentDeclarationResponse(
    val id: String,
    @SerializedName("wage_obligation") val wageObligation: String,
    @SerializedName("declared_amount") val declaredAmount: Long,
    val currency: String,
    @SerializedName("payment_date") val paymentDate: String,
    @SerializedName("payment_method") val paymentMethod: String,
    @SerializedName("transaction_reference") val transactionReference: String,
    @SerializedName("declared_by_phone") val declaredByPhone: String,
    @SerializedName("declared_at") val declaredAt: String,
    val status: String,
    @SerializedName("review_notes") val reviewNotes: String,
    // True when Jawwal Pay itself confirmed the transfer (automatic mode).
    @SerializedName("provider_confirmed") val providerConfirmed: Boolean? = null
)

// Manual mode «حوّلت الأجر». Amount, currency and method are set by the server.
data class DeclarePaymentRequest(
    @SerializedName("transaction_reference") val transactionReference: String = ""
)

// ── «تحويل الأجر» ─────────────────────────────────────────────────────────────

/** GET wages/{id}/payment/ — read-only; every value comes from the server. */
data class PaymentInfoResponse(
    @SerializedName("wage_id") val wageId: String,
    val mode: String,                         // "automatic" | "manual" | "wathb" (paid from the reserved balance)
    val status: String,
    val payable: Boolean,
    val amount: Long,                         // agorot
    @SerializedName("amount_display") val amountDisplay: String,
    @SerializedName("job_title") val jobTitle: String,
    @SerializedName("worker_name") val workerName: String,
    @SerializedName("worker_wallet") val workerWallet: String,
    @SerializedName("business_wallet") val businessWallet: String? = null,
    @field:Required @SerializedName("needs_wallet") val needsWallet: Boolean,
    val attempt: PaymentAttemptInfo? = null,
    /** Where the worker receives this wage, frozen at acceptance: "Jawwal Pay", "PalPay", «بنك فلسطين».
     *  Absent from older servers. */
    @SerializedName("worker_wallet_provider_name") val workerWalletProviderName: String? = null,
    /** mode wathb: the sentence to show instead of the transfer, from the server. */
    @SerializedName("wathb_note") val wathbNote: String? = null,
    /** The server's payment card (Jawwal Pay's transfer code when that shortcut is on); null: nothing to draw. */
    val collect: ServerCard? = null,
) {
    /** The provider to name on the screen; Jawwal Pay when the server does not say. */
    val walletProviderName: String get() = workerWalletProviderName?.takeIf { it.isNotBlank() } ?: "Jawwal Pay"
}

data class PaymentAttemptInfo(
    val status: String,                       // INITIATED | SUCCEEDED | FAILED | UNKNOWN
    val failure: String? = null,
    @SerializedName("resend_available_at") val resendAvailableAt: String? = null,
)

/** The SMS code, sent once and never kept. */
data class PaymentCodeRequest(val code: String)

data class DisputePaymentRequest(
    val category: String = "PAYMENT_NOT_RECEIVED",
    val description: String
)

// ── Disputes ──────────────────────────────────────────────────────────────────

data class AdminPhoneResolveRequest(
    val action: String,
    val notes: String
)

data class DisputeResponse(
    val id: String,
    val category: String,
    val assignment: String,
    @SerializedName("wage_obligation") val wageObligation: String? = null,
    @SerializedName("wage_obligation_status") val wageObligationStatus: String? = null,
    @SerializedName("disputed_declaration") val disputedDeclaration: String? = null,
    @SerializedName("raised_by_phone") val raisedByPhone: String,
    val description: String,
    val status: String,
    @SerializedName("assigned_to_phone") val assignedToPhone: String? = null,
    @SerializedName("created_at") val createdAt: String,
    @SerializedName("resolved_at") val resolvedAt: String? = null,
    @SerializedName("resolution_notes") val resolutionNotes: String? = null,
)

data class DisputeResolveRequest(
    @SerializedName("resolution_notes") val resolutionNotes: String,
)

// ── Notifications ─────────────────────────────────────────────────────────────

data class NotificationResponse(
    val id: String,
    @SerializedName("notification_type") val notificationType: String,
    val title: String,
    val body: String,
    @SerializedName("related_model") val relatedModel: String? = null,
    @SerializedName("related_id") val relatedId: String? = null,
    @SerializedName("is_read") val isRead: Boolean,
    @SerializedName("created_at") val createdAt: String,
)

// ── Admin verify declaration ───────────────────────────────────────────────────

/** Body of POST wages/{id}/acknowledge/. [password] only when the phone has neither a
 *  fingerprint nor a screen lock; null is left out of the JSON (device prompt passed). */
data class AcknowledgePaymentRequest(val password: String? = null)

// Sent to admin verify endpoint
data class AdminVerifyDeclarationRequest(
    val action: String,  // "verify" or "reject"
    @SerializedName("review_notes") val reviewNotes: String = ""
)

data class CancelRequest(val reason: String)

// ── Reports and blocks ────────────────────────────────────────────────────────

/** A worker reports a job ([job]); a business reports an applicant ([application], [block]). Nulls are left out. */
data class ReportRequest(
    val job: String? = null,
    val application: String? = null,
    val reason: String,
    val note: String = "",
    val block: Boolean? = null,
)

data class ReportResponse(
    val id: String,
    @field:Required val blocked: Boolean = false,
    val detail: String? = null,
)

/** One row of «المحظورون»: the business or worker I blocked. */
data class BlockResponse(
    val id: String,
    val name: String? = null,
    val role: String,
    @SerializedName("created_at") val createdAt: String,
)

data class BlockJobRequest(val job: String)

data class ReportPerson(
    @SerializedName("user_id") val userId: String? = null,
    val role: String? = null,
    val phone: String? = null,
    val name: String? = null,
    @SerializedName("business_profile_id") val businessProfileId: Int? = null,
    @SerializedName("worker_profile_id") val workerProfileId: Int? = null,
    @SerializedName("business_status") val businessStatus: String? = null,
    @SerializedName("is_verified") val isVerified: Boolean = false,
    @SerializedName("is_active") val isActive: Boolean = true,
)

data class ReportJob(
    val id: String,
    val title: String,
    val status: String? = null,
    @SerializedName("status_display") val statusDisplay: String? = null,
)

/** A row of the admin's «البلاغات». */
data class AdminReportResponse(
    val id: String,
    val status: String,
    @SerializedName("status_display") val statusDisplay: String? = null,
    val reason: String,
    @SerializedName("reason_display") val reasonDisplay: String? = null,
    val note: String? = null,
    @SerializedName("target_type") val targetType: String,
    @field:Required val blocked: Boolean = false,
    @SerializedName("is_test") val isTest: Boolean = false,
    @SerializedName("created_at") val createdAt: String,
    val reporter: ReportPerson? = null,
    val target: ReportPerson? = null,
    val job: ReportJob? = null,
    @SerializedName("resolution_action") val resolutionAction: String? = null,
    @SerializedName("resolution_note") val resolutionNote: String? = null,
    @SerializedName("resolved_at") val resolvedAt: String? = null,
)

data class ReportResolveRequest(val action: String, val note: String = "")

// ── Institution programmes ────────────────────────────────────────────────────

/** One row of «دفعات الدعم»: a weekly payment an institution says it sent to this business. */
data class SupportPaymentResponse(
    val id: String,
    val institution: String,
    val programme: String? = null,
    @SerializedName("week_number") val weekNumber: Int,
    @SerializedName("week_start") val weekStart: String,
    @SerializedName("week_end") val weekEnd: String,
    @SerializedName("verified_days") val verifiedDays: Int = 0,
    /** Agorot. */
    val amount: Long = 0,
    @SerializedName("amount_display") val amountDisplay: String? = null,
    val reference: String? = null,
    /** PENDING, CONFIRMED or NOT_RECEIVED. */
    val status: String,
    @SerializedName("status_display") val statusDisplay: String? = null,
    @SerializedName("recorded_at") val recordedAt: String? = null,
    @SerializedName("responded_at") val respondedAt: String? = null,
) {
    val isPending: Boolean get() = status == "PENDING"
}

/** The programme a day of fund support belongs to. */
data class DailySupportProgramme(val id: Int, val name: String)

/**
 * One row of daily support from the Wathb fund in «دفعات الدعم» (GET programmes/daily-support/):
 * a business-day of a programme, paid, ready, waiting for its workers, or held.
 */
data class DailySupportResponse(
    /** "<programme>-<business>-<YYYYMMDD>". */
    val id: String,
    /** The recorded transfer; null until the day is paid. Used to confirm or deny it. */
    @SerializedName("payment_id") val paymentId: Int? = null,
    /** "YYYY-MM-DD". */
    val date: String,
    val programme: DailySupportProgramme? = null,
    val workers: Int = 0,
    /** Agorot. */
    val amount: Long = 0,
    @SerializedName("amount_display") val amountDisplay: String? = null,
    /** PAID, READY, WAITING or HELD. */
    val state: String,
    @SerializedName("state_display") val stateDisplay: String? = null,
    @SerializedName("paid_at") val paidAt: String? = null,
    /** Masked, e.g. «••••1234». */
    val reference: String? = null,
    /** PENDING, CONFIRMED or NOT_RECEIVED; only once paid. */
    val status: String? = null,
    @SerializedName("status_display") val statusDisplay: String? = null,
    @SerializedName("responded_at") val respondedAt: String? = null,
    @SerializedName("can_respond") val canRespond: Boolean = false,
    /** Who pays: «دعم يومي من {المؤسسة}، يدفعه وَثْب» or «دعم يومي من صندوق وَثْب»; absent from an older server. */
    @SerializedName("source_display") val sourceDisplay: String? = null,
) {
    /** «استلمت» / «لم يصلني» are offered only for a paid day not answered yet. */
    val canAnswer: Boolean get() = canRespond && paymentId != null
}


// ── «محفظة استلام الأجر» ──

data class WalletProviderOption(val value: String, val name: String)

/** GET/POST workers/wage-wallet/. verification: "sms" (a code to the registered number) or "password". */
data class WageWalletResponse(
    val enabled: Boolean = false,
    @field:Required val provider: String = "JAWWAL_PAY",
    @SerializedName("provider_name") val providerName: String = "Jawwal Pay",
    @field:Required val wallet: String = "",
    @field:Required @SerializedName("uses_registered_phone") val usesRegisteredPhone: Boolean = true,
    val providers: List<WalletProviderOption> = emptyList(),
    val verification: String = "sms",
)

/** wallet: "" for the registered phone. Exactly one of code / currentPassword (nulls are not sent). */
data class WageWalletChangeRequest(
    val provider: String,
    val wallet: String,
    val code: String? = null,
    @SerializedName("current_password") val currentPassword: String? = null,
)
