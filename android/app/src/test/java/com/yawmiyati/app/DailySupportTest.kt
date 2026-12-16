package com.yawmiyati.app

import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.api.DailySupportResponse
import com.yawmiyati.app.data.api.JobListingResponse
import com.yawmiyati.app.data.api.ProgrammesApi
import com.yawmiyati.app.data.api.SupportPaymentResponse
import com.yawmiyati.app.data.programmes.DailySupportFormat
import com.yawmiyati.app.data.programmes.SupportItem
import com.yawmiyati.app.data.programmes.SupportList
import com.yawmiyati.app.data.programmes.SupportPaymentRepository
import com.yawmiyati.app.viewmodels.SupportPaymentActionState
import com.yawmiyati.app.viewmodels.SupportPaymentsUiState
import com.yawmiyati.app.viewmodels.SupportPaymentsViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.Response

/** «دفعات الدعم»: daily fund support next to the weekly institution payments, newest first. */
@OptIn(ExperimentalCoroutinesApi::class)
class DailySupportTest {
    private val gson = Gson()
    private val testDispatcher = StandardTestDispatcher()

    @Before fun setUp() { Dispatchers.setMain(testDispatcher) }
    @After fun tearDown() { Dispatchers.resetMain() }

    private val dailyJson = """
        [
          {"id": "3-7-20261208", "payment_id": 41, "date": "2026-12-08", "programme": {"id": 3, "name": "صندوق وَثْب"},
           "workers": 4, "amount": 4000, "amount_display": "٤٠ ₪", "state": "PAID", "state_display": "صُرفت",
           "paid_at": "2026-12-09T08:15:00+02:00", "reference": "••••1234", "status": "PENDING",
           "status_display": "بانتظار تأكيدك", "responded_at": null, "can_respond": true},
          {"id": "3-7-20261209", "payment_id": null, "date": "2026-12-09", "programme": {"id": 3, "name": "صندوق وَثْب"},
           "workers": 2, "amount": 2000, "amount_display": "٢٠ ₪", "state": "WAITING",
           "state_display": "بانتظار تأكيد العمال", "paid_at": null, "reference": null, "status": null,
           "status_display": null, "responded_at": null, "can_respond": false}
        ]
    """.trimIndent()

    private fun daily(): List<DailySupportResponse> =
        gson.fromJson(dailyJson, object : TypeToken<List<DailySupportResponse>>() {}.type)

    private fun weekly(id: String, recordedAt: String?, weekEnd: String = "2026-12-04") = SupportPaymentResponse(
        id = id, institution = "جمعية الأمل", weekNumber = 1, weekStart = "2026-11-28", weekEnd = weekEnd,
        amount = 8000, status = "PENDING", recordedAt = recordedAt
    )

    @Test fun `daily rows parse every field`() {
        val (paid, waiting) = daily()
        assertEquals("3-7-20261208", paid.id)
        assertEquals(41, paid.paymentId)
        assertEquals("2026-12-08", paid.date)
        assertEquals("صندوق وَثْب", paid.programme?.name)
        assertEquals(4, paid.workers)
        assertEquals(4000L, paid.amount)
        assertEquals("PAID", paid.state)
        assertEquals("••••1234", paid.reference)
        assertEquals("PENDING", paid.status)
        assertTrue(paid.canRespond)
        assertTrue(paid.canAnswer)

        assertNull(waiting.paymentId)
        assertNull(waiting.status)
        assertFalse(waiting.canAnswer)
        // can_respond without a payment id cannot be answered.
        assertFalse(paid.copy(paymentId = null).canAnswer)
    }

    @Test fun `daily card text`() {
        val (paid, waiting) = daily()
        assertEquals("دعم يومي من صندوق وَثْب", DailySupportFormat.TITLE)
        assertEquals("٨ ديسمبر ٢٠٢٦", DailySupportFormat.date(paid))
        assertEquals("٤٠ ₪", DailySupportFormat.amount(paid))
        assertEquals("١٢.٥٠ ₪", DailySupportFormat.amount(paid.copy(amountDisplay = null, amount = 1250)))
        assertEquals("رقم المرجع: ••••1234", DailySupportFormat.reference(paid))
        assertEquals("صُرفت", DailySupportFormat.state(paid))
        assertEquals("بانتظار تأكيدك", DailySupportFormat.status(paid))
        assertNull(DailySupportFormat.reference(waiting))
        assertNull(DailySupportFormat.status(waiting))
        assertEquals("موقوفة للمراجعة", DailySupportFormat.state(waiting.copy(state = "HELD", stateDisplay = null)))
    }

    @Test fun `worker counts agree with the number`() {
        assertEquals("عامل واحد", DailySupportFormat.workers(1))
        assertEquals("عاملان", DailySupportFormat.workers(2))
        assertEquals("٣ عمال", DailySupportFormat.workers(3))
        assertEquals("١٠ عمال", DailySupportFormat.workers(10))
        assertEquals("١١ عاملًا", DailySupportFormat.workers(11))
        assertEquals("١٠٠ عاملًا", DailySupportFormat.workers(100))
        assertEquals("١٠٣ عمال", DailySupportFormat.workers(103))
    }

    @Test fun `merge puts the newest first across both kinds`() {
        val (paid, waiting) = daily()
        val items = SupportList.merge(
            weekly = listOf(
                weekly("w-old", "2026-12-05T08:00:00Z"),
                weekly("w-new", "2026-12-09T07:00:00Z"),   // 09:00 Gaza, after the daily payment at 08:15
            ),
            daily = listOf(paid, waiting),
        )
        assertEquals(
            listOf("weekly:w-new", "daily:3-7-20261208", "daily:3-7-20261209", "weekly:w-old"),
            items.map { it.key }
        )
    }

    @Test fun `unpaid days sort by their date and weekly payments without a time by their week`() {
        val (_, waiting) = daily()                       // 2026-12-09, start of day in Gaza
        val items = SupportList.merge(
            weekly = listOf(weekly("w1", null, weekEnd = "2026-12-11"), weekly("w2", "2026-12-08T23:00:00Z")),
            daily = listOf(waiting),
        )
        assertEquals(listOf("weekly:w1", "weekly:w2", "daily:3-7-20261209"), items.map { it.key })
    }

    @Test fun `merge of empty lists is empty and keys never collide`() {
        assertTrue(SupportList.merge(emptyList(), emptyList()).isEmpty())
        val same = SupportList.merge(listOf(weekly("1", "2026-12-01T00:00:00Z")), listOf(daily()[0].copy(id = "1")))
        assertEquals(2, same.map { it.key }.toSet().size)
    }

    @Test fun `programme note is shown only when not blank`() {
        fun job(json: String) = gson.fromJson(json, JobListingResponse::class.java)
        assertEquals("هذه الفرصة مدعومة من جمعية الأمل.",
            job("""{"programme_note": " هذه الفرصة مدعومة من جمعية الأمل. "}""").supportedNote)
        assertNull(job("""{"programme_note": "   "}""").supportedNote)
        assertNull(job("""{"programme_note": null}""").supportedNote)
        assertNull(job("""{}""").supportedNote)
    }

    // ── the screen's view model ──

    private class FakeApi(
        val weekly: Response<List<SupportPaymentResponse>>,
        val daily: Response<List<DailySupportResponse>>,
        val answer: Response<DailySupportResponse>? = null,
    ) : ProgrammesApi {
        val calls = mutableListOf<String>()
        override suspend fun listSupportPayments() = weekly
        override suspend fun confirmSupportPayment(id: String): Response<SupportPaymentResponse> = error("unused")
        override suspend fun reportSupportPaymentNotReceived(id: String): Response<SupportPaymentResponse> = error("unused")
        override suspend fun listDailySupport() = daily
        override suspend fun confirmDailySupport(paymentId: Int): Response<DailySupportResponse> {
            calls += "confirm:$paymentId"; return answer!!
        }
        override suspend fun reportDailySupportNotReceived(paymentId: Int): Response<DailySupportResponse> {
            calls += "not-received:$paymentId"; return answer!!
        }
        override suspend fun reserve(): Response<com.yawmiyati.app.data.api.ReserveSummaryResponse> =
            Response.error(404, """{"detail": "Not found."}""".toResponseBody())
        override suspend fun notifyReserveTransfer(body: com.yawmiyati.app.data.api.ReserveTransferNotice):
            Response<com.yawmiyati.app.data.api.ReserveClaimAck> = error("unused")
        override suspend fun requestReserveRefund(body: com.yawmiyati.app.data.api.ProgrammeIdRequest):
            Response<com.yawmiyati.app.data.api.ReserveRefundResponse> = error("unused")
    }

    private fun <T> notFound(): Response<T> = Response.error(404, """{"detail": "Not found."}""".toResponseBody())

    @Test fun `an older server without the reserved balance hides it`() = runTest(testDispatcher) {
        val repo = com.yawmiyati.app.data.programmes.ReserveRepository(
            FakeApi(Response.success(emptyList()), Response.success(emptyList())))
        org.junit.Assert.assertFalse(repo.visible())
    }

    @Test fun `an older server without daily support still shows the weekly list`() = runTest(testDispatcher) {
        val vm = SupportPaymentsViewModel(SupportPaymentRepository(
            FakeApi(Response.success(listOf(weekly("12", "2026-12-05T08:00:00Z"))), notFound())))
        advanceUntilIdle()
        val state = vm.uiState.value as SupportPaymentsUiState.Success
        assertEquals(listOf("weekly:12"), state.items.map { it.key })
    }

    @Test fun `both lists load into one`() = runTest(testDispatcher) {
        val vm = SupportPaymentsViewModel(SupportPaymentRepository(
            FakeApi(Response.success(listOf(weekly("12", "2026-12-05T08:00:00Z"))), Response.success(daily()))))
        advanceUntilIdle()
        val state = vm.uiState.value as SupportPaymentsUiState.Success
        assertEquals(listOf("daily:3-7-20261208", "daily:3-7-20261209", "weekly:12"), state.items.map { it.key })
    }

    @Test fun `only daily rows and no weekly ones is not empty`() = runTest(testDispatcher) {
        val vm = SupportPaymentsViewModel(SupportPaymentRepository(
            FakeApi(Response.success(emptyList()), Response.success(daily()))))
        advanceUntilIdle()
        assertEquals(2, (vm.uiState.value as SupportPaymentsUiState.Success).items.size)
    }

    @Test fun `nothing at all is empty, and a weekly failure is an error`() = runTest(testDispatcher) {
        val empty = SupportPaymentsViewModel(SupportPaymentRepository(
            FakeApi(Response.success(emptyList()), notFound())))
        val failed = SupportPaymentsViewModel(SupportPaymentRepository(
            FakeApi(notFound(), Response.success(daily()))))
        advanceUntilIdle()
        assertEquals(SupportPaymentsUiState.Empty, empty.uiState.value)
        assertTrue(failed.uiState.value is SupportPaymentsUiState.Error)
    }

    @Test fun `confirming a daily row posts its payment id and shows the updated day`() = runTest(testDispatcher) {
        val updated = daily()[0].copy(status = "CONFIRMED", statusDisplay = "أكّدت الاستلام", canRespond = false)
        val api = FakeApi(Response.success(emptyList()), Response.success(daily()), Response.success(updated))
        val vm = SupportPaymentsViewModel(SupportPaymentRepository(api))
        advanceUntilIdle()
        val row = (vm.uiState.value as SupportPaymentsUiState.Success).items.first() as SupportItem.Daily
        vm.confirm(row)
        advanceUntilIdle()
        assertEquals(listOf("confirm:41"), api.calls)
        assertTrue(vm.actionState.value is SupportPaymentActionState.Done)
        val after = (vm.uiState.value as SupportPaymentsUiState.Success).items.first() as SupportItem.Daily
        assertEquals("CONFIRMED", after.day.status)
        assertFalse(after.day.canAnswer)
    }

    @Test fun `a daily row without a payment id is not sent`() = runTest(testDispatcher) {
        val api = FakeApi(Response.success(emptyList()), Response.success(daily()))
        val vm = SupportPaymentsViewModel(SupportPaymentRepository(api))
        advanceUntilIdle()
        val waiting = (vm.uiState.value as SupportPaymentsUiState.Success).items[1]
        vm.reportNotReceived(waiting)
        advanceUntilIdle()
        assertTrue(api.calls.isEmpty())
        assertEquals(SupportPaymentActionState.Idle, vm.actionState.value)
    }
}
