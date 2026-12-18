package com.yawmiyati.app.data.admin

import com.yawmiyati.app.data.api.PayableAssignment
import com.yawmiyati.app.data.api.PayeeWalletRequest
import com.yawmiyati.app.data.api.PayeeWalletResult
import com.yawmiyati.app.ui.utils.formatArabicDate
import com.yawmiyati.app.ui.utils.toLocalPhone

/**
 * The admin's «تغيير محفظة الأجر» for one assignment whose wage is not declared paid yet, and «محفظة الأجر» of a worker
 * (iOS PayeeWalletSheet and WorkerPayableAssignmentsSheet): the worker called, he cannot receive at the wallet frozen
 * on the assignment, the admin changes it the same day.
 */
object PayeeWalletRules {
    const val TITLE = "تغيير محفظة الأجر"
    const val EMPTY = "لا مهام مقبولة بأجر لم يُعلن دفعه."

    /** The providers offered, only once the server allows another than Jawwal Pay (wage_wallet_choice_enabled). */
    val PROVIDERS = listOf("JAWWAL_PAY" to "Jawwal Pay", "PALPAY" to "PalPay", "BANK_OF_PALESTINE" to "بنك فلسطين")
    const val DEFAULT_PROVIDER = "JAWWAL_PAY"

    fun intro(jobTitle: String) = "لهذه المهمة وحدها: «$jobTitle». يصل صاحب العمل إشعار بالمحفظة الجديدة."

    fun canSave(number: String, note: String) = number.isNotBlank() && note.isNotBlank()

    /** The number as typed (any digits) in ASCII, keeping a leading "+"; the reason trimmed. */
    fun request(provider: String, number: String, note: String) =
        PayeeWalletRequest(provider, ReserveAdmin.wallet(number), note.trim())

    fun doneMessage(r: PayeeWalletResult) =
        "صارت محفظة الأجر: ${r.workerWalletProviderName} ${r.workerWallet.toLocalPhone()}"

    fun screenTitle(workerName: String) = "محفظة الأجر: $workerName"

    fun subtitle(a: PayableAssignment) = "${a.business} · ${formatArabicDate(a.workDate)}"

    fun walletLine(a: PayableAssignment) = "المحفظة: ${a.workerWalletProviderName} ${a.workerWallet.toLocalPhone()}"
}
