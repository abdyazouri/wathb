package com.yawmiyati.app

import com.yawmiyati.app.PlacementFixtures.application
import com.yawmiyati.app.PlacementFixtures.day
import com.yawmiyati.app.PlacementFixtures.payDay
import com.yawmiyati.app.PlacementFixtures.periodPay
import com.yawmiyati.app.PlacementFixtures.placement
import com.yawmiyati.app.PlacementFixtures.seat
import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.api.PeriodPayResponse
import com.yawmiyati.app.data.api.PlacementApplicationResponse
import com.yawmiyati.app.data.api.PlacementResponse
import com.yawmiyati.app.data.api.QualificationResponse
import com.yawmiyati.app.data.api.SeatAbsencesResponse
import com.yawmiyati.app.data.api.SeatResponse
import com.yawmiyati.app.data.placements.PlacementErrors
import com.yawmiyati.app.data.placements.PlacementResult
import com.yawmiyati.app.data.placements.PlacementsGate
import com.yawmiyati.app.data.placements.PlacementsRepository
import com.yawmiyati.app.viewmodels.AdminPeriodPaysViewModel
import com.yawmiyati.app.viewmodels.HostPeriodPaysViewModel
import com.yawmiyati.app.viewmodels.HostPlacementViewModel
import com.yawmiyati.app.viewmodels.PlacementAction
import com.yawmiyati.app.viewmodels.QualificationViewModel
import com.yawmiyati.app.viewmodels.SeatViewModel
import com.yawmiyati.app.viewmodels.WorkerPlacementsViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class PlacementViewModelsTest {
    private val dispatcher = StandardTestDispatcher()

    @Before fun setUp() { Dispatchers.setMain(dispatcher); AppRules.set(null); PlacementsGate.set(null) }
    @After fun tearDown() { Dispatchers.resetMain(); AppRules.set(null); PlacementsGate.set(null) }

    /** Every call fails unless a test overrides it: a view model never reaches an endpoint it should not. */
    private open class StubRepository : PlacementsRepository() {
        val calls = mutableListOf<String>()
        override suspend fun listPlacements(programme: Int?): PlacementResult<List<PlacementResponse>> = run { calls += "listPlacements"; PlacementResult.Success(emptyList()) }
        override suspend fun listSeats(): PlacementResult<List<SeatResponse>> = run { calls += "listSeats"; PlacementResult.Success(emptyList()) }
    }

    // ── the worker ──

    @Test fun `the worker's list sets the gate, apply reloads and reports`() = runTest(dispatcher) {
        val repo = object : StubRepository() {
            var applied = false
            override suspend fun listPlacements(programme: Int?) = PlacementResult.Success(
                listOf(if (applied) placement(1, application = application()) else placement(1)))
            override suspend fun apply(id: Int, coverNote: String): PlacementResult<PlacementApplicationResponse> {
                calls += "apply:$id:$coverNote"; applied = true; return PlacementResult.Success(application())
            }
        }
        val vm = WorkerPlacementsViewModel(repo)
        vm.load(); advanceUntilIdle()
        assertFalse(vm.state.value.loading)
        assertEquals(1, vm.state.value.placements.size)
        assertEquals(true, PlacementsGate.workerHasSomething.value)

        vm.apply(1, "أرغب"); advanceUntilIdle()
        assertTrue(repo.calls.contains("apply:1:أرغب"))
        assertTrue(vm.action.value is PlacementAction.Done)
        assertEquals("PENDING", vm.state.value.placements.first().myApplication?.status)
    }

    @Test fun `a worker with nothing on the lists has no entry point`() = runTest(dispatcher) {
        val vm = WorkerPlacementsViewModel(StubRepository())
        vm.load(); advanceUntilIdle()
        assertTrue(vm.state.value.placements.isEmpty())
        assertEquals(false, PlacementsGate.workerHasSomething.value)
    }

    @Test fun `the seat loads its days, absences and period pays, and confirms the period once`() = runTest(dispatcher) {
        val repo = object : StubRepository() {
            var confirmed = false
            override suspend fun getSeat(id: Int) = PlacementResult.Success(seat(id, days = listOf(day("2027-01-03", "a1", "RECORDED"), day("2027-01-04", "a2", "ABSENT"))))
            override suspend fun seatAbsences(id: Int) = PlacementResult.Success(SeatAbsencesResponse(seatId = id, status = "ACTIVE", unexcusedStreak = listOf("2027-01-04")))
            override suspend fun periodPays(seat: Int?) = PlacementResult.Success(listOf(periodPay(status = if (confirmed) "VERIFIED" else "AWAITING_ACK", seatId = seat ?: 0)))
            override suspend fun confirmPeriod(id: Int, password: String?): PlacementResult<PeriodPayResponse> {
                calls += "confirm:$id:${password ?: "-"}"; confirmed = true; return PlacementResult.Success(periodPay(status = "VERIFIED"))
            }
        }
        val vm = SeatViewModel(repo)
        vm.load(21); advanceUntilIdle()
        assertEquals(2, vm.state.value.days.size)
        assertEquals(listOf("2027-01-04"), vm.state.value.absences?.unexcusedStreak)
        assertTrue(vm.state.value.periodPays.single().awaitsWorker)

        vm.confirmPeriod(21, 31, password = "secret"); advanceUntilIdle()
        assertEquals(listOf("confirm:31:secret"), repo.calls.filter { it.startsWith("confirm") })
        assertTrue(vm.action.value is PlacementAction.Done)
        assertEquals("VERIFIED", vm.state.value.periodPays.single().status)
    }

    @Test fun `a server refusal reaches the screen as the server's Arabic, with its code`() = runTest(dispatcher) {
        val repo = object : StubRepository() {
            override suspend fun getSeat(id: Int) = PlacementResult.Success(seat(id))
            override suspend fun seatAbsences(id: Int) = PlacementResult.Success(SeatAbsencesResponse(seatId = id, status = "ACTIVE"))
            override suspend fun periodPays(seat: Int?) = PlacementResult.Success(listOf(periodPay(status = "DUE")))
            override suspend fun reportPeriod(id: Int, category: String, description: String) =
                PlacementResult.Error("لا يمكن الإبلاغ قبل إعلان الدفع.", "not_declared", 400)
        }
        val vm = SeatViewModel(repo)
        vm.load(21); advanceUntilIdle()
        vm.reportPeriod(21, 31, "PAYMENT_NOT_RECEIVED", ""); advanceUntilIdle()
        val error = vm.action.value as PlacementAction.Error
        assertEquals("لا يمكن الإبلاغ قبل إعلان الدفع.", error.message)
        assertEquals("not_declared", error.code)
        vm.resetAction()
        assertTrue(vm.action.value is PlacementAction.Idle)
    }

    @Test fun `a seat that cannot be loaded shows the message, not a crash`() = runTest(dispatcher) {
        val repo = object : StubRepository() {
            override suspend fun getSeat(id: Int) = PlacementResult.Error("المقعد غير موجود.", status = 404)
        }
        val vm = SeatViewModel(repo)
        vm.load(99); advanceUntilIdle()
        assertNull(vm.state.value.seat)
        assertEquals("المقعد غير موجود.", vm.state.value.error)
    }

    // ── the host ──

    @Test fun `the host offers a seat to an applicant and the placement reloads`() = runTest(dispatcher) {
        val repo = object : StubRepository() {
            var offered = false
            override suspend fun getPlacement(id: Int) = PlacementResult.Success(placement(id).copy(seatsHeld = if (offered) 1 else 0))
            override suspend fun applications(id: Int) = PlacementResult.Success(listOf(application(11, if (offered) "OFFERED" else "PENDING")))
            override suspend fun placementSeats(id: Int) = PlacementResult.Success(if (offered) listOf(seat(21, "OFFERED")) else emptyList())
            override suspend fun offer(id: Int, app: Int): PlacementResult<PlacementApplicationResponse> {
                calls += "offer:$id:$app"; offered = true; return PlacementResult.Success(application(app, "OFFERED").copy(seatId = 21))
            }
        }
        val vm = HostPlacementViewModel(repo)
        vm.load(1); advanceUntilIdle()
        assertEquals("PENDING", vm.state.value.applications.single().status)
        vm.offer(1, 11); advanceUntilIdle()
        assertEquals(listOf("offer:1:11"), repo.calls.filter { it.startsWith("offer") })
        assertEquals("OFFERED", vm.state.value.applications.single().status)
        assertEquals(1, vm.state.value.seats.size)
        assertEquals(1, vm.state.value.placement?.seatsHeld)
    }

    @Test fun `the host's period pays list the ones to transfer first`() = runTest(dispatcher) {
        val repo = object : StubRepository() {
            override suspend fun periodPays(seat: Int?) = PlacementResult.Success(listOf(
                periodPay(1, "OPEN"), periodPay(2, "LATE").copy(effectiveDueDate = "2027-01-03"), periodPay(3, "DUE").copy(effectiveDueDate = "2027-02-03"), periodPay(4, "VERIFIED")))
        }
        val vm = HostPeriodPaysViewModel(repo)
        vm.load(); advanceUntilIdle()
        assertEquals(listOf(2, 3, 1, 4), vm.pays.value.map { it.id })
    }

    // ── the admin ──

    @Test fun `the admin's marks map a generated day's wage to its period, and nothing is called while placements are off`() = runTest(dispatcher) {
        val repo = object : StubRepository() {
            override suspend fun periodPays(seat: Int?): PlacementResult<List<PeriodPayResponse>> {
                calls += "periodPays"; return PlacementResult.Success(listOf(periodPay(31, "DISPUTED"), periodPay(32, "OPEN"), periodPay(33, "AWAITING_ACK")))
            }
            override suspend fun periodPay(id: Int): PlacementResult<PeriodPayResponse> {
                calls += "periodPay:$id"
                return PlacementResult.Success(periodPay(id, if (id == 31) "DISPUTED" else "AWAITING_ACK", days = listOf(payDay("2027-01-03", "wg$id-a"), payDay("2027-01-04", "wg$id-b"))))
            }
        }
        val vm = AdminPeriodPaysViewModel(repo)
        AppRules.set(PlacementFixtures.rulesOff)
        vm.load(); advanceUntilIdle()
        assertTrue(repo.calls.isEmpty())
        assertNull(vm.marks.value.payOf("wg31-a"))

        AppRules.set(PlacementFixtures.rulesOn)
        vm.load(); advanceUntilIdle()
        assertEquals(listOf("periodPays", "periodPay:31", "periodPay:33"), repo.calls)  // an OPEN period has nothing to mark
        assertEquals(31, vm.marks.value.payOf("wg31-a")?.id)
        assertEquals(31, vm.marks.value.payOf("wg31-b")?.id)
        assertEquals(33, vm.marks.value.payOf("wg33-a")?.id)
        assertNull(vm.marks.value.payOf("other"))
        assertNull(vm.marks.value.payOf(null))
    }

    @Test fun `the admin settles a disputed period through the period endpoint`() = runTest(dispatcher) {
        val repo = object : StubRepository() {
            override suspend fun periodPays(seat: Int?) = PlacementResult.Success(emptyList<PeriodPayResponse>())
            override suspend fun settlePeriod(id: Int, action: String, notes: String): PlacementResult<PeriodPayResponse> {
                calls += "settle:$id:$action:$notes"; return PlacementResult.Success(periodPay(id, "VERIFIED"))
            }
        }
        AppRules.set(PlacementFixtures.rulesOn)
        val vm = AdminPeriodPaysViewModel(repo)
        vm.settle(31, "verify", "اتصلت بالعامل"); advanceUntilIdle()
        assertTrue(repo.calls.contains("settle:31:verify:اتصلت بالعامل"))
        assertTrue(vm.action.value is PlacementAction.Done)
    }

    // ── the worker's qualification ──

    @Test fun `the qualification loads and a consent is recorded by kind`() = runTest(dispatcher) {
        val repo = object : StubRepository() {
            var visible = false
            override suspend fun qualification() = PlacementResult.Success(QualificationResponse(educationLevel = "DIPLOMA", documentsEnabled = false,
                consents = mapOf("CANDIDATE_VISIBILITY" to com.yawmiyati.app.data.api.ConsentStateResponse(given = visible, text = "نص"))))
            override suspend fun consent(kind: String, given: Boolean): PlacementResult<QualificationResponse> {
                calls += "consent:$kind:$given"; visible = given; return qualification()
            }
        }
        val vm = QualificationViewModel(repo)
        vm.load(); advanceUntilIdle()
        assertEquals("DIPLOMA", vm.state.value.qualification?.educationLevel)
        assertFalse(vm.state.value.qualification!!.documentsEnabled)
        vm.consent("CANDIDATE_VISIBILITY", true); advanceUntilIdle()
        assertEquals(listOf("consent:CANDIDATE_VISIBILITY:true"), repo.calls.filter { it.startsWith("consent") })
        assertTrue(vm.state.value.qualification!!.consents["CANDIDATE_VISIBILITY"]!!.given)
        assertEquals("سُجِّلت موافقتك", (vm.action.value as PlacementAction.Done).message)
    }

    @Test fun `the period-only wording never shows a raw code`() {
        assertFalse(PlacementErrors.PERIOD_ONLY.contains("placement_period"))
        assertTrue(PlacementErrors.PERIOD_ONLY.contains("صفحة المقعد"))
    }
}
