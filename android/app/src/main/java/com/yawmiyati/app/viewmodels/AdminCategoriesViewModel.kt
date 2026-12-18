package com.yawmiyati.app.viewmodels

import androidx.lifecycle.viewModelScope
import com.yawmiyati.app.data.admin.AdminResult
import com.yawmiyati.app.data.admin.AdminToolsRepository
import com.yawmiyati.app.data.admin.AppRules
import com.yawmiyati.app.data.admin.CategoryRules
import com.yawmiyati.app.data.api.CategoryBody
import com.yawmiyati.app.data.api.CategoryRow
import kotlinx.coroutines.launch

/**
 * «القطاعات»: the list, the form (add or edit), stop / reactivate and delete. After a change the list and the app's
 * choices everywhere else (app/rules/) load again, as iOS.
 */
class AdminCategoriesViewModel(private val repository: AdminToolsRepository = AdminToolsRepository()) :
    AdminLoadViewModel<List<CategoryRow>>() {

    override suspend fun fetch() = repository.categories()

    private suspend fun reloadEverywhere() {
        reload()
        AppRules.refresh()
    }

    /** The form's «حفظ» for a new sector ([row] null) or an edit: null when saved, or the error to show in the form. */
    suspend fun save(row: CategoryRow?, body: CategoryBody): String? =
        if (row == null) perform({ repository.addCategory(body) }) { toast(CategoryRules.ADDED); reloadEverywhere() }
        else perform({ repository.updateCategory(row.id, body) }) { toast(CategoryRules.SAVED); reloadEverywhere() }

    fun setActive(c: CategoryRow, active: Boolean) {
        viewModelScope.launch {
            when (val r = repository.updateCategory(c.id, CategoryBody(active = active))) {
                is AdminResult.Success -> { toast(CategoryRules.toggledMessage(active)); reloadEverywhere() }
                is AdminResult.Error -> toast(r.message)
            }
        }
    }

    /** In use, the server says to stop it instead: its sentence is the snackbar. */
    fun delete(c: CategoryRow) {
        viewModelScope.launch {
            when (val r = repository.deleteCategory(c.id)) {
                is AdminResult.Success -> { toast(CategoryRules.DELETED); reloadEverywhere() }
                is AdminResult.Error -> toast(r.message)
            }
        }
    }
}
