package com.yawmiyati.app

import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.api.AppRulesPayload
import com.yawmiyati.app.data.api.PlacementsRules
import com.yawmiyati.app.data.api.TolerantJson
import com.yawmiyati.app.data.placements.PlacementResult
import com.yawmiyati.app.data.placements.PlacementsGate
import com.yawmiyati.app.data.placements.PlacementsRepository
import com.yawmiyati.app.data.placements.isPlacementDay
import com.yawmiyati.app.viewmodels.PlacementLogic
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The rule above all (docs/PLACEMENTS.md, section 14): on a server where placements are off, or for a user on no
 * placement programme, no placement entry point exists: every card, tab, menu item and form field stays hidden.
 */
class PlacementsGateTest {
    @After fun tearDown() { AppRules.set(null); PlacementsGate.set(null) }

    @Test fun `placements off in the rules response means no entry point`() {
        // The rules a server without PLACEMENTS_ENABLED sends: no `placements` key at all.
        val rules = TolerantJson.gson.fromJson("""{"version":3,"lists":{"category":[{"value":"FOOD","label":"طعام"}]},"texts":{}}""", AppRulesPayload::class.java)
        assertNull(rules.placements)
        assertFalse(PlacementsGate.enabled(rules))
        // Even a worker who (somehow) has something to show sees nothing while the server says off.
        assertFalse(PlacementsGate.workerShows(rules, hasSomething = true))
        assertFalse(PlacementsGate.workerShows(PlacementFixtures.rulesOff, hasSomething = true))
        // No rules at all (offline at start): off.
        assertFalse(PlacementsGate.enabled(null))
        assertFalse(PlacementsGate.workerShows(null, true))
        // The default rules object the screens fall back to carries no lists: nothing to offer.
        assertTrue(PlacementsGate.rules(null).options("excuse_kind").isEmpty())
        assertEquals(14, PlacementsGate.rules(null).maxExtensionDays)
    }

    @Test fun `placements on in the rules response, but the worker has nothing, still hides the worker entry points`() {
        assertTrue(PlacementsGate.enabled(PlacementFixtures.rulesOn))
        assertFalse(PlacementsGate.workerShows(PlacementFixtures.rulesOn, hasSomething = false))
        assertFalse(PlacementsGate.workerShows(PlacementFixtures.rulesOn, hasSomething = null))  // not checked yet: hidden
        assertTrue(PlacementsGate.workerShows(PlacementFixtures.rulesOn, hasSomething = true))
    }

    @Test fun `the rules placements object is parsed with its lists and defaults`() {
        val json = """{"version":4,"lists":{},"placements":{"lists":{"extension_reason":[{"value":"BANK_DELAY","label":"تأخر البنك","technical":false},
            {"value":"TECHNICAL","label":"عطل تقني","technical":true}],"pay_period":[{"value":"MONTH","label":"شهر"}]},
            "defaults":{"pay_period":"MONTH","pay_grace_days":3,"max_extension_days":10},"texts":{"consent":"نص"}}}"""
        val rules = TolerantJson.gson.fromJson(json, AppRulesPayload::class.java)
        assertTrue(PlacementsGate.enabled(rules))
        val p: PlacementsRules = PlacementsGate.rules(rules)
        assertEquals(listOf("BANK_DELAY" to "تأخر البنك", "TECHNICAL" to "عطل تقني"), p.options("extension_reason"))
        assertEquals("شهر", p.label("pay_period", "MONTH"))
        assertEquals("WEEK", p.label("pay_period", "WEEK"))  // unknown value: shown as is
        assertEquals(10, p.maxExtensionDays)
        assertEquals(3, p.defaultInt("pay_grace_days"))
        assertEquals("MONTH", p.defaultText("pay_period"))
        assertEquals("نص", p.text("consent", "built in"))
        assertEquals("built in", p.text("missing", "built in"))
    }

    @Test fun `refreshWorker never calls the server while placements are off`() = runTest {
        var calls = 0
        val repo = object : PlacementsRepository() {
            override suspend fun listPlacements(programme: Int?) = run { calls++; PlacementResult.Success(listOf(PlacementFixtures.placement())) }
            override suspend fun listSeats() = run { calls++; PlacementResult.Success(emptyList<com.yawmiyati.app.data.api.SeatResponse>()) }
        }
        PlacementsGate.refreshWorker(repo, PlacementFixtures.rulesOff)
        assertEquals(0, calls)
        assertEquals(false, PlacementsGate.workerHasSomething.value)

        PlacementsGate.refreshWorker(repo, PlacementFixtures.rulesOn)
        assertEquals(2, calls)
        assertEquals(true, PlacementsGate.workerHasSomething.value)
    }

    @Test fun `refreshWorker with empty lists means nothing to show, and a failed load keeps what was known`() = runTest {
        val empty = object : PlacementsRepository() {
            override suspend fun listPlacements(programme: Int?) = PlacementResult.Success(emptyList<com.yawmiyati.app.data.api.PlacementResponse>())
            override suspend fun listSeats() = PlacementResult.Success(emptyList<com.yawmiyati.app.data.api.SeatResponse>())
        }
        PlacementsGate.refreshWorker(empty, PlacementFixtures.rulesOn)
        assertEquals(false, PlacementsGate.workerHasSomething.value)

        PlacementsGate.set(true)
        val failing = object : PlacementsRepository() {
            override suspend fun listPlacements(programme: Int?) = PlacementResult.Error("تعذّر الاتصال بالخادم")
            override suspend fun listSeats() = PlacementResult.Error("تعذّر الاتصال بالخادم")
        }
        PlacementsGate.refreshWorker(failing, PlacementFixtures.rulesOn)
        assertEquals(true, PlacementsGate.workerHasSomething.value)
    }

    @Test fun `an assignment is a placement day only with placement_seat_id, which older servers never send`() {
        assertFalse(PlacementFixtures.assignment("a").isPlacementDay)
        assertTrue(PlacementFixtures.assignment("b", placementSeatId = 21).isPlacementDay)
        assertTrue(PlacementLogic.showsDailyWageActions(PlacementFixtures.assignment("a")))
        assertFalse(PlacementLogic.showsDailyWageActions(PlacementFixtures.assignment("b", placementSeatId = 21)))
        assertTrue(PlacementLogic.showsDailyWageActions(null))
    }
}
