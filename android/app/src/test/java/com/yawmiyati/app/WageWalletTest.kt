package com.yawmiyati.app

import com.google.gson.Gson
import com.yawmiyati.app.data.api.AppConfigResponse
import com.yawmiyati.app.data.api.PaymentInfoResponse
import com.yawmiyati.app.data.api.WageWalletResponse
import com.yawmiyati.app.viewmodels.wageWalletRequest
import com.yawmiyati.app.viewmodels.wageWalletSummary
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** «محفظة استلام الأجر» (worker) and the frozen provider on «تحويل الأجر» (business). */
class WageWalletTest {
    private val payment = """{"wage_id":"w","mode":"manual","status":"DUE","payable":true,"amount":8000,""" +
        """"amount_display":"٨٠ ₪","job_title":"t","worker_name":"n","worker_wallet":"+970569123987",""" +
        """"needs_wallet":false"""

    @Test
    fun `the payment screen names the frozen provider`() {
        val info = Gson().fromJson("$payment,\"worker_wallet_provider_name\":\"PalPay\"}", PaymentInfoResponse::class.java)
        assertEquals("PalPay", info.walletProviderName)
    }

    @Test
    fun `an older server means Jawwal Pay`() {
        val info = Gson().fromJson("$payment}", PaymentInfoResponse::class.java)
        assertEquals("Jawwal Pay", info.walletProviderName)
        val blank = Gson().fromJson("$payment,\"worker_wallet_provider_name\":\"\"}", PaymentInfoResponse::class.java)
        assertEquals("Jawwal Pay", blank.walletProviderName)
    }

    @Test
    fun `the choice is off unless the server turns it on`() {
        assertFalse(Gson().fromJson("{}", AppConfigResponse::class.java).wageWalletChoiceEnabled)
        assertTrue(Gson().fromJson("""{"wage_wallet_choice_enabled":true}""", AppConfigResponse::class.java)
            .wageWalletChoiceEnabled)
    }

    @Test
    fun `a change sends the code or the password, never both`() {
        val gson = Gson()
        val sms = gson.toJsonTree(wageWalletRequest("PALPAY", false, "٠٥٦٩١٢٣٩٨٧", "sms", "١٢٣٤٥٦", "secret")).asJsonObject
        assertEquals(setOf("provider", "wallet", "code"), sms.keySet())
        assertEquals("0569123987", sms["wallet"].asString)
        assertEquals("123456", sms["code"].asString)
        val password = gson.toJsonTree(wageWalletRequest("BANK_OF_PALESTINE", true, "0569", "password", "", "secret"))
            .asJsonObject
        assertEquals(setOf("provider", "wallet", "current_password"), password.keySet())
        assertEquals("", password["wallet"].asString)
        val plus = wageWalletRequest("PALPAY", false, " +970569123987 ", "sms", "123456", "")
        assertEquals("+970569123987", plus.wallet)
        assertNull(plus.currentPassword)
    }

    @Test
    fun `the profile summary`() {
        val body = """{"enabled":true,"provider":"PALPAY","provider_name":"PalPay","wallet":"+970569123987",""" +
            """"uses_registered_phone":false,"providers":[{"value":"JAWWAL_PAY","name":"Jawwal Pay"}],"verification":"sms"}"""
        val wallet = Gson().fromJson(body, WageWalletResponse::class.java)
        assertEquals("PalPay: 0569123987", wageWalletSummary(wallet) { "0" + it.removePrefix("+970") })
        val mine = Gson().fromJson("""{"provider_name":"Jawwal Pay","uses_registered_phone":true}""",
            WageWalletResponse::class.java)
        assertEquals("Jawwal Pay: رقمك المسجّل", wageWalletSummary(mine) { it })
        assertEquals("sms", mine.verification)
    }
}
