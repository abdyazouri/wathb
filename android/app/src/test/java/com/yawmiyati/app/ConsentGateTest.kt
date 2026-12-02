package com.yawmiyati.app

import com.google.gson.Gson
import com.yawmiyati.app.data.api.UserResponse
import com.yawmiyati.app.data.auth.ConsentGate
import com.yawmiyati.app.ui.screens.auth.CONSENT_VERSION
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Consent v2: /auth/me says consent_required, and any 403 consent_required opens the consent screen. */
class ConsentGateTest {

    @Test
    fun `the app sends consent version 2`() {
        assertEquals(2, CONSENT_VERSION)
    }

    @Test
    fun `recognises the server's consent_required error only`() {
        val body = """{"error":"consent_required","detail":"يجب الموافقة على الشروط وسياسة الخصوصية المحدّثة قبل المتابعة."}"""
        assertTrue(ConsentGate.isRequiredError(403, body))
        assertFalse(ConsentGate.isRequiredError(400, body))
        assertFalse(ConsentGate.isRequiredError(403, """{"error":"password_change_required","detail":"…"}"""))
        assertFalse(ConsentGate.isRequiredError(403, null))
    }

    @Test
    fun `reads consent_required from auth me, false when missing`() {
        val me = """{"id":"1","phone":"+970599000000","role":"WORKER","is_verified":false,""" +
            """"date_joined":"2026-12-01T00:00:00Z","consent_required":true}"""
        assertTrue(Gson().fromJson(me, UserResponse::class.java).consentRequired)
        val old = me.replace(""","consent_required":true""", "")
        assertFalse(Gson().fromJson(old, UserResponse::class.java).consentRequired)
    }
}
