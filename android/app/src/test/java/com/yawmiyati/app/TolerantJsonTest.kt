package com.yawmiyati.app

import com.yawmiyati.app.data.api.DecodingErrors
import com.yawmiyati.app.data.api.MoneyAmount
import com.yawmiyati.app.data.api.ReserveSummaryResponse
import com.yawmiyati.app.data.api.TolerantJson
import com.yawmiyati.app.data.api.WageObligationResponse
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** A missing, null, mistyped or new field never breaks a whole screen; what cannot be read keeps its path. */
class TolerantJsonTest {
    private val gson = TolerantJson.gson

    @Test fun `missing and null required fields get defaults, optional ones stay null`() {
        val wage = gson.fromJson("""{"id": "w-1", "assignment": null, "amount": 5000, "status": "DUE", "new_field": 1}""",
            WageObligationResponse::class.java)
        assertEquals("", wage.assignment)        // null on a required field
        assertEquals("", wage.jobTitle)          // missing
        assertEquals(emptyList<Any>(), wage.declarations)
        assertNull(wage.workerName)              // optional: stays null
        assertEquals(5000L, wage.amount)
    }

    @Test fun `a mistyped field reads its default and nested models get theirs`() {
        val s = gson.fromJson("""{"enabled": "yes", "merchant": null, "accounts": [{"id": 1, "free": {"amount": "x"}}]}""",
            ReserveSummaryResponse::class.java)
        assertEquals(false, s.enabled)
        assertEquals("", s.merchant.wallet)
        assertEquals(MoneyAmount(0, ""), s.accounts[0].free)
        assertEquals("", s.accounts[0].programme.name)
    }

    @Test fun `what cannot be read keeps its path for the admin`() {
        val e = com.google.gson.JsonSyntaxException("java.lang.IllegalStateException: Expected BEGIN_ARRAY but was STRING at line 1 column 2 path \$.accounts")
        val message = DecodingErrors.adminMessage(e)!!
        assertTrue(message.startsWith("ردّ غير متوقع من الخادم.\n"))
        assertTrue(message.contains("\$.accounts"))
    }
}
