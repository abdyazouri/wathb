package com.yawmiyati.app

import com.google.gson.reflect.TypeToken
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.admin.PayeeWalletRules
import com.yawmiyati.app.data.api.DecodingException
import com.yawmiyati.app.data.api.PayableAssignment
import com.yawmiyati.app.data.api.PayeeWalletRequest
import com.yawmiyati.app.data.api.PayeeWalletResult
import com.yawmiyati.app.data.api.TolerantJson
import kotlinx.coroutines.runBlocking
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import retrofit2.Response

/**
 * The admin's «محفظة الأجر» of a worker and «تغيير محفظة الأجر» of one assignment: the JSON of backend
 * accounts/wage_wallet_api.py and the rules of iOS PayeeWalletSheet / WorkerPayableAssignmentsSheet.
 */
class PayeeWalletAdminTest {
    private val gson = TolerantJson.gson

    private val json = """[{"assignment": "7a1b2c3d-0000-4000-8000-000000000001", "job_title": "تحميل بضائع",
        "business": "مخبز الأمل", "work_date": "2026-12-18", "wage_status": null, "worker_wallet": "+970599123456",
        "worker_wallet_provider": "JAWWAL_PAY", "worker_wallet_provider_name": "Jawwal Pay"},
        {"assignment": "7a1b2c3d-0000-4000-8000-000000000002", "job_title": "تنظيف", "business": "مطعم",
        "work_date": "2026-12-17", "wage_status": "DUE", "worker_wallet": "+972569111222",
        "worker_wallet_provider": "PALPAY", "worker_wallet_provider_name": "PalPay"}]"""

    private fun read(text: String): List<PayableAssignment> =
        gson.fromJson(text, object : TypeToken<List<PayableAssignment>>() {}.type)

    @Test fun `the payable assignments decode, with or without a wage yet`() {
        val (first, second) = read(json)
        assertNull(first.wageStatus)
        assertEquals("DUE", second.wageStatus)
        assertEquals("+970599123456", first.workerWallet)
        assertEquals("Jawwal Pay", first.workerWalletProviderName)
        assertNull(read(json.replace("\"wage_status\": null, ", ""))[0].wageStatus)  // absent
    }

    @Test fun `the wallet a wage goes to is never defaulted`() {
        try {
            read(json.replace("\"worker_wallet\": \"+970599123456\",", ""))
            fail("read without worker_wallet")
        } catch (e: DecodingException) {
            assertTrue(e.path, e.path.contains("worker_wallet"))
        }
    }

    @Test fun `the lines and sentences`() {
        val a = read(json)[0]
        assertEquals("المحفظة: Jawwal Pay 0599123456", PayeeWalletRules.walletLine(a))
        assertTrue(PayeeWalletRules.subtitle(a), PayeeWalletRules.subtitle(a).startsWith("مخبز الأمل · "))
        assertEquals("محفظة الأجر: أحمد", PayeeWalletRules.screenTitle("أحمد"))
        assertEquals("لهذه المهمة وحدها: «تحميل بضائع». يصل صاحب العمل إشعار بالمحفظة الجديدة.",
            PayeeWalletRules.intro("تحميل بضائع"))
        val result = gson.fromJson("""{"assignment": "x", "worker_wallet": "+972569111222",
            "worker_wallet_provider": "PALPAY", "worker_wallet_provider_name": "PalPay"}""", PayeeWalletResult::class.java)
        assertEquals("صارت محفظة الأجر: PalPay 0569111222", PayeeWalletRules.doneMessage(result))
    }

    @Test fun `saving needs a number and a reason, the number is sent in ASCII`() {
        assertTrue(PayeeWalletRules.canSave("0599", "اتصل"))
        assertFalse(PayeeWalletRules.canSave(" ", "اتصل"))
        assertFalse(PayeeWalletRules.canSave("0599", ""))
        assertEquals(PayeeWalletRequest("PALPAY", "0599123456", "لا يستلم على جوال باي"),
            PayeeWalletRules.request("PALPAY", " ٠٥٩٩ ١٢٣ ٤٥٦ ", " لا يستلم على جوال باي "))
        assertEquals("+970599123456", PayeeWalletRules.request("JAWWAL_PAY", "+970 599-123-456", "x").wallet)
        assertEquals("""{"provider":"JAWWAL_PAY","wallet":"0599","note":"x"}""",
            gson.toJson(PayeeWalletRules.request(PayeeWalletRules.DEFAULT_PROVIDER, "0599", "x")))
        assertEquals(listOf("JAWWAL_PAY", "PALPAY", "BANK_OF_PALESTINE"), PayeeWalletRules.PROVIDERS.map { it.first })
    }

    @Test fun `the requests go to the worker and the assignment, and the server's refusal is shown`() = runBlocking {
        val calls = mutableListOf<Pair<String, List<Any?>>>()
        val repository = AdminToolsRepository(fakeToolsApi { method, args ->
            calls += method to args
            when (method) {
                "payableAssignments" -> Response.success(read(json))
                else -> Response.error<PayeeWalletResult>(409,
                    """{"detail": "أُعلن دفع هذا الأجر، فلا تتغيّر محفظته.", "assignment": "أُعلن دفع هذا الأجر، فلا تتغيّر محفظته."}"""
                        .toResponseBody("application/json".toMediaType()))
            }
        })
        assertEquals(2, (repository.payableAssignments(14) as AdminResult.Success).data.size)
        val refused = repository.setPayeeWallet("a-1", PayeeWalletRequest("JAWWAL_PAY", "0599123456", "x"))
        assertEquals("أُعلن دفع هذا الأجر، فلا تتغيّر محفظته.", (refused as AdminResult.Error).message)
        assertEquals(listOf("payableAssignments" to listOf<Any?>(14),
            "setPayeeWallet" to listOf<Any?>("a-1", PayeeWalletRequest("JAWWAL_PAY", "0599123456", "x"))), calls)
    }
}
