package com.yawmiyati.app

import com.yawmiyati.app.data.auth.PasswordChange
import com.yawmiyati.app.viewmodels.ChangePasswordRules
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PasswordChangeTest {
    @After fun reset() = PasswordChange.clear()

    @Test fun onlyTheServersCodeOn403RaisesTheScreen() {
        val body = """{"error": "password_change_required", "detail": "يجب اختيار كلمة مرور جديدة قبل المتابعة."}"""
        assertTrue(PasswordChange.isRequiredError(403, body))
        assertFalse(PasswordChange.isRequiredError(401, body))
        assertFalse(PasswordChange.isRequiredError(403, """{"error": "error", "detail": "ليس لديك صلاحية"}"""))
        assertFalse(PasswordChange.isRequiredError(403, null))
    }

    @Test fun temporaryPasswordStaysInMemoryUntilCleared() {
        PasswordChange.require(temporary = "K7MP3QXZ2A")
        assertTrue(PasswordChange.required.value)
        assertEquals("K7MP3QXZ2A", PasswordChange.temporaryPassword)
        PasswordChange.require()  // a later 403 keeps the remembered one
        assertEquals("K7MP3QXZ2A", PasswordChange.temporaryPassword)
        PasswordChange.forgetTemporary()
        assertNull(PasswordChange.temporaryPassword)
        assertTrue(PasswordChange.required.value)
        PasswordChange.clear()
        assertFalse(PasswordChange.required.value)
    }

    @Test fun formRules() {
        assertEquals(null, ChangePasswordRules.problem("K7MP3QXZ2A", "Gaza-2026!", "Gaza-2026!"))
        assertTrue(ChangePasswordRules.problem("", "Gaza-2026!", "Gaza-2026!")!!.contains("المؤقتة"))
        assertTrue(ChangePasswordRules.problem("K7MP3QXZ2A", "short", "short")!!.contains("8"))
        assertTrue(ChangePasswordRules.problem("K7MP3QXZ2A", "Gaza-2026!", "Gaza-2027!")!!.contains("غير متطابقتين"))
        assertTrue(ChangePasswordRules.problem("Gaza-2026!", "Gaza-2026!", "Gaza-2026!")!!.contains("مختلفة"))
    }
}
