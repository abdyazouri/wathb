package com.yawmiyati.app.viewmodels

import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.api.PayableAssignment

/** «محفظة الأجر» of one worker: the assignments whose wage is not declared paid yet; the list again after a change. */
class AdminWorkerWalletViewModel(
    private val workerId: Int,
    private val repository: AdminToolsRepository = AdminToolsRepository(),
) : AdminLoadViewModel<List<PayableAssignment>>() {
    // As iOS: once the list is shown, a failed reload keeps it.
    override val toastsLateErrors = false

    override suspend fun fetch() = repository.payableAssignments(workerId)

    /** After «تغيير محفظة الأجر»: its sentence, then the list again. */
    fun changed(message: String) {
        toast(message)
        load()
    }
}
