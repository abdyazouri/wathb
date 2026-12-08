package com.yawmiyati.app.data.push

import com.yawmiyati.app.navigation.Screen

/** What a tapped push carries (the server's data payload, delivered as intent extras). */
data class PushTarget(val relatedModel: String, val relatedId: String)

object PushRouting {
    const val EXTRA_MODEL = "related_model"
    const val EXTRA_ID = "related_id"

    /** The screen a tapped push opens for this role; the notifications list when there is no direct screen. */
    fun routeFor(role: String?, target: PushTarget): String? = when (role) {
        "WORKER" -> when {
            target.relatedModel == "JobListing" && target.relatedId.isNotBlank() -> Screen.JobDetail.createRoute(target.relatedId)
            else -> Screen.WorkerNotifications.route
        }
        "BUSINESS" -> when {
            // «دفعات الدعم» is a list: it opens with or without the payment's id.
            target.relatedModel == "SupportPayment" -> Screen.SupportPayments.route
            target.relatedId.isBlank() -> Screen.BusinessNotifications.route
            target.relatedModel == "JobListing" -> Screen.JobApplications.createRoute(target.relatedId)
            target.relatedModel == "WageObligation" -> Screen.WagePayment.createRoute(target.relatedId)
            else -> Screen.BusinessNotifications.route
        }
        "ADMIN" -> Screen.AdminVerification.route
        else -> null
    }
}
