package com.yawmiyati.app.data.admin

import com.yawmiyati.app.data.api.AdminToolsApi
import com.yawmiyati.app.data.api.ApiClient
import com.yawmiyati.app.data.api.CategoryBody

/** The admin's tools of AdminToolsApi: every request as iOS sends it. */
class AdminToolsRepository(private val api: AdminToolsApi = ApiClient.adminToolsApi) {
    // «القطاعات»
    suspend fun categories() = adminCall { api.categories() }
    suspend fun addCategory(body: CategoryBody) = adminCall { api.addCategory(body) }
    suspend fun updateCategory(id: Int, body: CategoryBody) = adminCall { api.updateCategory(id, body) }
    suspend fun deleteCategory(id: Int) = adminCallNoContent { api.deleteCategory(id) }
}
