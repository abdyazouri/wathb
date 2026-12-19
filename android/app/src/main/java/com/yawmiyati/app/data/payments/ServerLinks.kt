package com.yawmiyati.app.data.payments

/**
 * How a link the server sends is opened (the card's button, the dial action on a payout). A tel: link opens the
 * dialer (ACTION_DIAL: the payer still presses Call, and no CALL_PHONE permission) with the code ready; anything else
 * opens in the browser or its app.
 */
object ServerLinks {
    enum class Kind { DIAL, VIEW }

    data class Target(val kind: Kind, val uri: String)

    /** null for a link the app does not open. In a tel: link a # stays %23 (a raw one would start a fragment and be
     *  dropped) and * is kept as is, so Jawwal Pay's *268*…# reaches the dialer whole. */
    fun target(url: String?): Target? {
        val link = url?.trim().orEmpty()
        return when {
            link.startsWith("tel:", ignoreCase = true) ->
                Target(Kind.DIAL, "tel:" + link.substring(4).replace("#", "%23"))
            link.startsWith("https://", ignoreCase = true) -> Target(Kind.VIEW, link)
            else -> null
        }
    }

    /** Shown left to right inside an Arabic line: a code of digits, * and # has no letters to set its direction. */
    fun ltr(text: String): String = "⁦$text⁩"
}
