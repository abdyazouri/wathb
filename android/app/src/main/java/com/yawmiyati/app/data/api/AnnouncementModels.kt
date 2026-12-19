package com.yawmiyati.app.data.api

import com.google.gson.annotations.SerializedName

/** «إرسال إشعار» (backend notifications/announcements.py). */
data class AnnouncementRequest(
    val title: String,
    val body: String,
    /** TESTERS / WORKERS / BUSINESSES / ALL / PHONES */
    val audience: String,
    val phones: List<String>,
    val preview: Boolean,
)

data class AnnouncementPreview(
    val recipients: Int,
    @SerializedName("unknown_phones") val unknownPhones: List<String>,
)

data class AnnouncementSent(
    val sent: Int,
    @SerializedName("unknown_phones") val unknownPhones: List<String>,
)

data class AnnouncementRecord(
    val id: String,
    @SerializedName("sent_at") val sentAt: String,
    val title: String,
    /** The text as the admin wrote it (only shown). */
    val body: String = "",
    val audience: String,
    val recipients: Int,
)
