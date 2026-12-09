package com.yawmiyati.app

import com.google.gson.Gson
import com.yawmiyati.app.data.api.AppConfigResponse
import com.yawmiyati.app.data.api.PhoneCodeSentResponse
import com.yawmiyati.app.data.api.RegisterWorkerRequest
import com.yawmiyati.app.data.api.UserResponse
import com.yawmiyati.app.data.api.redactSecrets
import com.yawmiyati.app.data.auth.PhoneCodeRepository
import com.yawmiyati.app.data.auth.PhoneCodeResult
import com.yawmiyati.app.ui.components.extractPhoneCode
import com.yawmiyati.app.viewmodels.PhoneCodeViewModel
import com.yawmiyati.app.viewmodels.canSkipVerification
import com.yawmiyati.app.viewmodels.sanitizePhoneCode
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

/** SMS phone codes: registration, «نسيت كلمة السر؟» and «تأكيد رقمي». */
@OptIn(ExperimentalCoroutinesApi::class)
class PhoneCodeTest {

    private val dispatcher = StandardTestDispatcher()
    @Before fun setUp() { Dispatchers.setMain(dispatcher) }
    @After fun tearDown() { Dispatchers.resetMain() }

    private var now = 1_000_000L

    private inner class FakeServer : PhoneCodeRepository() {
        var nextSend: PhoneCodeResult<PhoneCodeSentResponse>? = null
        var nextVerify: PhoneCodeResult<String>? = null
        var nextReset: PhoneCodeResult<String>? = null
        val resets = mutableListOf<Triple<String, String, String>>()

        override suspend fun sendCode(phone: String, purpose: String) =
            nextSend ?: PhoneCodeResult.Success(PhoneCodeSentResponse("أرسلنا الرمز.", resendAfter = 60, expiresIn = 600))
        override suspend fun verifyCode(phone: String, purpose: String, code: String) =
            nextVerify ?: PhoneCodeResult.Success("tok-$phone")
        override suspend fun resetPassword(phone: String, phoneToken: String, newPassword: String): PhoneCodeResult<String> {
            resets += Triple(phone, phoneToken, newPassword)
            return nextReset ?: PhoneCodeResult.Success("تم تغيير كلمة المرور. سجّل الدخول بها.")
        }
        override suspend fun sendMyCode() = sendCode("", "")
        override suspend fun verifyMyPhone(code: String): PhoneCodeResult<UserResponse> =
            PhoneCodeResult.Success(UserResponse("u1", null, "0599", "WORKER", false, "2026-01-01", phoneVerified = true))
        override suspend fun me() = UserResponse("u1", null, "0599", "WORKER", false, "2026-01-01", phoneVerified = false)
    }

    private fun vm(server: FakeServer) = PhoneCodeViewModel(server, clock = { now })

    @Test
    fun `the code is read from Wathb's SMS, also in Arabic-Indic digits`() {
        assertEquals("123456", extractPhoneCode("رمز وثب: 123456\nلا تعطه لأحد."))
        assertEquals("123456", extractPhoneCode("رمز التسجيل في تطبيق وثب: 123456\nلا تعطه لأحد."))
        assertEquals("123456", extractPhoneCode("رمز استعادة كلمة السر في تطبيق وثب: 123456\nلا تعطه لأحد."))
        assertEquals("123456", extractPhoneCode("رمز تأكيد رقمك في تطبيق وثب: 123456\nلا تعطه لأحد."))
        assertEquals("123456", extractPhoneCode("رمز وثب: ١٢٣٤٥٦\nلا تعطه لأحد."))
        assertNull(extractPhoneCode("رمز 12345"))
        assertNull(extractPhoneCode(null))
    }

    @Test
    fun `the code field keeps six digits only and turns Arabic-Indic digits into 0-9`() {
        assertEquals("123456", sanitizePhoneCode("١٢٣ 45-6789"))
        assertEquals("", sanitizePhoneCode("abc"))
    }

    @Test
    fun `send shows the code step with the server's 60-second wait`() = runTest(dispatcher) {
        val vm = vm(FakeServer())
        vm.send(" 0599000001 ", PhoneCodeViewModel.REGISTER); advanceUntilIdle()
        assertTrue(vm.state.value.codeSent)
        assertEquals(now + 60_000L, vm.state.value.resendAtMillis)
        assertEquals("أرسلنا الرمز.", vm.state.value.notice)
    }

    @Test
    fun `a cooldown keeps the code step and waits retry_after`() = runTest(dispatcher) {
        val server = FakeServer().apply {
            nextSend = PhoneCodeResult.Error("انتظر قليلاً قبل طلب رمز جديد.", "cooldown", retryAfterSeconds = 42)
        }
        val vm = vm(server)
        vm.send("0599000001", PhoneCodeViewModel.REGISTER); advanceUntilIdle()
        assertTrue(vm.state.value.codeSent)
        assertEquals(now + 42_000L, vm.state.value.resendAtMillis)
        assertEquals("انتظر قليلاً قبل طلب رمز جديد.", vm.state.value.error)
    }

    @Test
    fun `registering without a code needs it not required, and a failed send or 2 minutes`() {
        // Required by the server: never.
        assertFalse(canSkipVerification(required = true, sendFailed = true, elapsedMillis = 10 * 60_000L))
        assertFalse(canSkipVerification(required = true, sendFailed = false, elapsedMillis = 120_000L))
        // Sent fine and under 2 minutes on the code step: no.
        assertFalse(canSkipVerification(required = false, sendFailed = false, elapsedMillis = 0L))
        assertFalse(canSkipVerification(required = false, sendFailed = false, elapsedMillis = 119_999L))
        // The code failed to send: yes.
        assertTrue(canSkipVerification(required = false, sendFailed = true, elapsedMillis = 0L))
        // 2 minutes on the code step: yes.
        assertTrue(canSkipVerification(required = false, sendFailed = false, elapsedMillis = 120_000L))
    }

    @Test
    fun `send_failed allows asking again at once, without the 60-second wait`() = runTest(dispatcher) {
        val server = FakeServer()
        val vm = vm(server)
        vm.send("0599000001", PhoneCodeViewModel.REGISTER); advanceUntilIdle()
        assertEquals(now + 60_000L, vm.state.value.resendAtMillis)
        assertFalse(vm.state.value.sendFailed)
        server.nextSend = PhoneCodeResult.Error("تعذّر إرسال الرسالة. حاول مرة أخرى.", "send_failed")
        vm.send("0599000001", PhoneCodeViewModel.REGISTER); advanceUntilIdle()
        assertNull(vm.state.value.resendAtMillis)
        assertTrue(vm.state.value.sendFailed)
        assertEquals("تعذّر إرسال الرسالة. حاول مرة أخرى.", vm.state.value.error)
        server.nextSend = null
        vm.send("0599000001", PhoneCodeViewModel.REGISTER); advanceUntilIdle()
        assertFalse(vm.state.value.sendFailed)
    }

    @Test
    fun `the code step remembers when it opened, and forgets it on leaving`() = runTest(dispatcher) {
        val vm = vm(FakeServer())
        val opened = now
        vm.send("0599000001", PhoneCodeViewModel.REGISTER); advanceUntilIdle()
        now += 30_000L
        vm.send("0599000001", PhoneCodeViewModel.REGISTER); advanceUntilIdle()  // resend keeps the start
        assertEquals(opened, vm.state.value.codeStepSinceMillis)
        vm.backToForm()
        assertNull(vm.state.value.codeStepSinceMillis)
    }

    @Test
    fun `a sending failure stays on the form with the server's detail`() = runTest(dispatcher) {
        val server = FakeServer().apply { nextSend = PhoneCodeResult.Error("رقم الهاتف هذا مسجّل مسبقاً.", "phone") }
        val vm = vm(server)
        vm.send("0599000001", PhoneCodeViewModel.REGISTER); advanceUntilIdle()
        assertFalse(vm.state.value.codeSent)
        assertEquals("رقم الهاتف هذا مسجّل مسبقاً.", vm.state.value.error)
    }

    @Test
    fun `a wrong code shows the server's detail and gives no token`() = runTest(dispatcher) {
        val server = FakeServer().apply { nextVerify = PhoneCodeResult.Error("الرمز غير صحيح. بقيت ٤ محاولات.", "wrong") }
        val vm = vm(server)
        vm.send("0599000001", PhoneCodeViewModel.REGISTER); advanceUntilIdle()
        var token: String? = null
        vm.verify("0599000001", PhoneCodeViewModel.REGISTER, "111111") { token = it }; advanceUntilIdle()
        assertNull(token)
        assertTrue(vm.state.value.codeSent)
        assertEquals("الرمز غير صحيح. بقيت ٤ محاولات.", vm.state.value.error)
    }

    @Test
    fun `a verified token is reused for the same phone only, until it expires`() = runTest(dispatcher) {
        val vm = vm(FakeServer())
        var token: String? = null
        vm.verify("0599000001", PhoneCodeViewModel.REGISTER, "123456") { token = it }; advanceUntilIdle()
        assertEquals("tok-0599000001", token)
        assertEquals("tok-0599000001", vm.validToken("0599000001"))
        assertNull(vm.validToken("0599000002"))
        now += 900_000L
        assertNull(vm.validToken("0599000001"))
    }

    @Test
    fun `reset needs matching passwords, then sends phone, token and password`() = runTest(dispatcher) {
        val server = FakeServer()
        val vm = vm(server)
        vm.verify("0599000001", PhoneCodeViewModel.RESET_PASSWORD, "123456"); advanceUntilIdle()
        vm.resetPassword("0599000001", "newpass123", "newpass124"); advanceUntilIdle()
        assertEquals("كلمتا المرور غير متطابقتين", vm.state.value.error)
        assertTrue(server.resets.isEmpty())
        vm.resetPassword("0599000001", "newpass123", "newpass123"); advanceUntilIdle()
        assertEquals(listOf(Triple("0599000001", "tok-0599000001", "newpass123")), server.resets)
        assertEquals("تم تغيير كلمة المرور. سجّل الدخول بها.", vm.state.value.resetDone)
    }

    @Test
    fun `an expired reset token goes back to the phone step`() = runTest(dispatcher) {
        val server = FakeServer().apply { nextReset = PhoneCodeResult.Error("انتهت صلاحية التأكيد. ابدأ من جديد.", "token") }
        val vm = vm(server)
        vm.verify("0599000001", PhoneCodeViewModel.RESET_PASSWORD, "123456"); advanceUntilIdle()
        vm.resetPassword("0599000001", "newpass123", "newpass123"); advanceUntilIdle()
        assertNull(vm.state.value.phoneToken)
        assertFalse(vm.state.value.codeSent)
        assertEquals("انتهت صلاحية التأكيد. ابدأ من جديد.", vm.state.value.error)
    }

    @Test
    fun `my phone loads unverified, then verifies`() = runTest(dispatcher) {
        val vm = vm(FakeServer())
        vm.loadMyPhone(); advanceUntilIdle()
        assertEquals(false, vm.state.value.phoneVerified)
        vm.sendMine(); advanceUntilIdle()
        vm.verifyMine("123456"); advanceUntilIdle()
        assertEquals(true, vm.state.value.phoneVerified)
    }

    @Test
    fun `server errors give the code, detail and retry_after`() {
        val e = PhoneCodeRepository.errorFromBody(
            """{"error":"hourly","detail":"طلبت رموزاً كثيرة. حاول بعد ساعة.","retry_after":1800}"""
        )
        assertEquals("hourly", e.code)
        assertEquals("طلبت رموزاً كثيرة. حاول بعد ساعة.", e.message)
        assertEquals(1800, e.retryAfterSeconds)
    }

    @Test
    fun `config flags parse and default to off`() {
        val on = Gson().fromJson("""{"sms_otp_enabled":true,"phone_verification_required":true}""", AppConfigResponse::class.java)
        assertTrue(on.smsOtpEnabled && on.phoneVerificationRequired)
        val off = Gson().fromJson("""{"min_supported_version_code":1}""", AppConfigResponse::class.java)
        assertFalse(off.smsOtpEnabled || off.phoneVerificationRequired)
    }

    @Test
    fun `registration sends phone_token only when there is one`() {
        val gson = Gson()
        assertFalse(gson.toJson(RegisterWorkerRequest("0599", "pw", fullName = "x", consentVersion = 2)).contains("phone_token"))
        assertTrue(gson.toJson(RegisterWorkerRequest("0599", "pw", fullName = "x", consentVersion = 2, phoneToken = "t"))
            .contains("\"phone_token\":\"t\""))
        assertTrue(Gson().fromJson("""{"id":"1","phone":"0599","role":"WORKER","is_verified":false,"date_joined":"x","phone_verified":true}""",
            UserResponse::class.java).phoneVerified)
    }

    @Test
    fun `debug logs mask the phone token`() {
        assertFalse(redactSecrets("""{"phone_token":"abc.def","code":"123456"}""").contains("abc.def"))
    }
}
