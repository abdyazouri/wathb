package com.yawmiyati.app.viewmodels

/** A report or a block sent from the job details or the applicants screen. */
sealed interface ModerationState {
    object Idle : ModerationState
    object Loading : ModerationState
    data class Reported(val message: String, val blocked: Boolean) : ModerationState
    object Blocked : ModerationState
    data class Error(val message: String) : ModerationState
}
