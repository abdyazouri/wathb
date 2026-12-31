package com.yawmiyati.app.data.api

import com.google.gson.annotations.SerializedName
import com.yawmiyati.app.BuildConfig
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.GET

/** GET app/config/ — the server sends snake_case keys. Its apk_download_url is ignored: updates come from Google Play. */
data class AppConfigResponse(
    @field:Required @SerializedName("min_supported_version_code") val minSupportedVersionCode: Int = 0,
    @SerializedName("latest_version_code") val latestVersionCode: Int = 0,
    @SerializedName("support_whatsapp") val supportWhatsapp: String = "",
    /** SMS codes: registration code, «نسيت كلمة السر؟», «تأكيد رقمي». False hides all three. */
    @SerializedName("sms_otp_enabled") val smsOtpEnabled: Boolean = false,
    /** Registration needs a phone_token (only meaningful with sms_otp_enabled). */
    @field:Required @SerializedName("phone_verification_required") val phoneVerificationRequired: Boolean = false,
    /** «محفظة استلام الأجر» in the worker's profile. False (or absent) hides it. */
    @SerializedName("wage_wallet_choice_enabled") val wageWalletChoiceEnabled: Boolean = false,
    /** «وَثْب يدفع عنكم» offered in the admin's programme form. False (or absent) hides it. */
    @SerializedName("wathb_pays_enabled") val wathbPaysEnabled: Boolean = false,
    /** True on the demo service only; production never sends the key (the demo tools stay hidden). */
    @SerializedName("demo_mode") val demoMode: Boolean = false,
    /** «فرص العمل الممتدة» exist on this server (docs/PLACEMENTS.md); the rules' `placements` object is what the app reads. */
    @SerializedName("placements_enabled") val placementsEnabled: Boolean = false,
)

interface ConfigApiService {
    @GET("app/config/")
    suspend fun getConfig(): AppConfigResponse

    /** The labels, lists and sentences the server decides (public). */
    @GET("app/rules/")
    suspend fun getRules(): AppRulesPayload
}

object ConfigApi {
    private val retrofit by lazy {
        Retrofit.Builder()
            .baseUrl(BuildConfig.API_BASE_URL)
            .client(OkHttpClient.Builder().addInterceptor(ApiClient.placementsInterceptor).build())
            .addConverterFactory(GsonConverterFactory.create(TolerantJson.gson))
            .build()
    }
    val service: ConfigApiService by lazy { retrofit.create(ConfigApiService::class.java) }
}
