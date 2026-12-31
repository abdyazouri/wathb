package com.yawmiyati.app.data.placements

import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.api.AppRulesPayload
import com.yawmiyati.app.data.api.AssignmentResponse
import com.yawmiyati.app.data.api.PlacementsRules
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Whether «فرص العمل الممتدة» show at all (docs/PLACEMENTS.md, section 14): only while the server's rules carry the
 * `placements` object (the key exists only while PLACEMENTS_ENABLED), and for a worker only while they have something
 * to show (a placement on a list they are on, an application or a seat). A user on a server where placements are off,
 * or on no placement programme, sees the app exactly as before: no card, tab, menu item or form field.
 */
object PlacementsGate {
    /** The server's rules say placements are on. */
    fun enabled(rules: AppRulesPayload? = AppRules.current.value): Boolean = rules?.placements != null

    fun rules(payload: AppRulesPayload? = AppRules.current.value): PlacementsRules = payload?.placements ?: PlacementsRules()

    private val _workerHasSomething = MutableStateFlow<Boolean?>(null)
    /** The worker is on a placement programme's list, applied, or holds a seat; null until checked. */
    val workerHasSomething: StateFlow<Boolean?> = _workerHasSomething.asStateFlow()

    /** The worker's entry points show only when the server says placements are on and the worker has something. */
    fun workerShows(rules: AppRulesPayload? = AppRules.current.value, hasSomething: Boolean? = _workerHasSomething.value): Boolean =
        enabled(rules) && hasSomething == true

    /** One look at the lists: a visible placement, an application or a seat. Nothing is called while off. */
    suspend fun refreshWorker(repository: PlacementsRepository = PlacementsRepository(), rules: AppRulesPayload? = AppRules.current.value) {
        if (!enabled(rules)) { _workerHasSomething.value = false; return }
        val placements = repository.listPlacements()
        val seats = repository.listSeats()
        _workerHasSomething.value = when {
            placements is PlacementResult.Success && placements.data.isNotEmpty() -> true
            seats is PlacementResult.Success && seats.data.isNotEmpty() -> true
            placements is PlacementResult.Success && seats is PlacementResult.Success -> false
            else -> _workerHasSomething.value  // could not load: keep what we knew
        }
    }

    fun set(hasSomething: Boolean?) { _workerHasSomething.value = hasSomething }
}

/** A generated day of a placement seat: the assignment JSON carries placement_seat_id while the server is on. */
val AssignmentResponse.isPlacementDay: Boolean get() = placementSeatId != null
