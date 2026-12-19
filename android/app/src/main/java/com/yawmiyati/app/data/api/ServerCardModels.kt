package com.yawmiyati.app.data.api

import com.google.gson.annotations.SerializedName

/**
 * What the server sends for paying through a provider (backend wages/payments/collect.py, iOS ServerCard): the app
 * only draws it, so the card (today Jawwal Pay's transfer code on «تحويل الأجر») changes with the server alone.
 */
data class ServerCard(
    val title: String,
    @SerializedName("status_display") val statusDisplay: String? = null,
    val lines: List<ServerCardLine>,
    val qr: String? = null,
    val note: String? = null,
    val button: ServerCardLink? = null,
    @SerializedName("refresh_label") val refreshLabel: String? = null,
)

/** One line of the card; [copy] is what the copy button copies (none: no button). */
data class ServerCardLine(val label: String, val value: String, val copy: String? = null)

/** The card's button: an https link, or a tel: transfer code that opens the dialer. */
data class ServerCardLink(val label: String, val url: String)
