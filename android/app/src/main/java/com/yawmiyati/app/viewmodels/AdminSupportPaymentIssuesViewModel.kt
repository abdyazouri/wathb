package com.yawmiyati.app.viewmodels

import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.admin.SupportPaymentIssueRules
import com.yawmiyati.app.data.api.SupportPaymentIssue

/** «مشاكل دفعات الدعم»: the «لم أستلمها» reports, and closing one with a note (the payment itself does not change). */
class AdminSupportPaymentIssuesViewModel(private val repository: AdminToolsRepository = AdminToolsRepository()) :
    AdminLoadViewModel<List<SupportPaymentIssue>>() {

    override suspend fun fetch() = repository.supportPaymentIssues()

    /** The row moves to «بلاغات أُغلقت» at once; on an error (e.g. 409, closed meanwhile) the list is read again. */
    suspend fun resolve(issue: SupportPaymentIssue, notes: String): String? {
        val failure = perform({ repository.resolveSupportPaymentIssue(issue.id, notes) }) { done ->
            (_state.value as? Loadable.Ready)?.data?.let {
                _state.value = Loadable.Ready(SupportPaymentIssueRules.resolving(it, done.id, done.resolvedAt, notes))
            }
            toast(SupportPaymentIssueRules.RESOLVED_TOAST)
        }
        if (failure != null) reload()
        return failure
    }
}
