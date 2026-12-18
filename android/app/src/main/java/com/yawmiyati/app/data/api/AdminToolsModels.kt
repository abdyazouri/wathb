package com.yawmiyati.app.data.api

import com.google.gson.annotations.SerializedName

/*
 * The JSON of the admin's tools (AdminToolsApi), same shapes as the iOS views that read them. What iOS reads as
 * optional is nullable here; everything else must be sent (TolerantJson).
 */

// ── «القطاعات» (backend jobs/admin_categories.py category_json; iOS CategoryRow) ──

data class CategoryRow(
    val id: Int,
    val code: String,
    @SerializedName("name_ar") val nameAr: String,
    @SerializedName("name_en") val nameEn: String,
    val keywords: String,
    @SerializedName("sort_order") val sortOrder: Int,
    val active: Boolean,
    @SerializedName("usage_display") val usageDisplay: String,
    @SerializedName("can_delete") val canDelete: Boolean,
    @SerializedName("can_stop") val canStop: Boolean,
)

/** Only the keys that are not null are sent (iOS CategoryBody). */
data class CategoryBody(
    @SerializedName("name_ar") val nameAr: String? = null,
    @SerializedName("name_en") val nameEn: String? = null,
    val keywords: String? = null,
    @SerializedName("sort_order") val sortOrder: Int? = null,
    val active: Boolean? = null,
)
