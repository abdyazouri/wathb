package com.yawmiyati.app.viewmodels

import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.api.AppErrorRow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** «أخطاء قراءة الردود»: the list, all of it or by the code typed (searched on «بحث», and again when cleared). */
class AdminAppErrorsViewModel(private val repository: AdminToolsRepository = AdminToolsRepository()) :
    AdminLoadViewModel<List<AppErrorRow>>() {
    private val _query = MutableStateFlow("")
    val query: StateFlow<String> = _query

    // As iOS: once a list is shown, a failed search leaves it as it was.
    override val toastsLateErrors = false

    override suspend fun fetch() = repository.appErrors(_query.value)

    fun setQuery(value: String) {
        _query.value = value
        if (value.isEmpty()) load()
    }
}
