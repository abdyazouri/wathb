# Google Play Data safety audit: Wathb Android (`com.wathb.app`)

Audit date: 2 December 2026. Build audited: `versionCode 7`, `versionName 1.2.0` (updated for reports and blocks; the dependency tree and manifest permissions are unchanged from 0.9.0-trial.3), release build type
(`android/app/build.gradle.kts:48-79`). Scope: the Android app only. The iPhone app, the observer web
dashboard and the website are covered only where they receive data that the Android app sends.

Sources: the Kotlin code under `android/app/src/main/java/com/yawmiyati/app/` (written `A/` below), the
backend under `backend/`, the release runtime dependency tree (`deps-release.txt`, Gradle
`releaseRuntimeClasspath`) and the merged release manifest (`merged-release-manifest.xml`), both generated
from the release build configuration. Line numbers are those of the working tree on the audit date.
Secret files exist and were not opened: `android/app/google-services.json`,
`android/keystore.properties` (both gitignored, `android/.gitignore:67` and `:48`).

Anything marked **VERIFY** is not settled by the code alone. The check to make is written next to it.

---

## 0. Short answers

| Question | Answer |
|---|---|
| Analytics SDK? | **None.** No `firebase-analytics`, `play-services-measurement*` or any third-party analytics library in the release classpath. |
| Crash reporting? | **None.** No Crashlytics, Sentry, Bugsnag or similar, in the app or on the server (`backend/requirements.txt`). |
| Advertising ID? | **Not used.** The merged manifest has no `com.google.android.gms.permission.AD_ID`, and the classpath has no `play-services-ads-identifier`. In Play Console, answer **No** to "Does your app use advertising ID?". |
| Device location leaves the phone? | **No.** GPS/network location is read only to put the worker's own pin on the map (`A/ui/screens/worker/WorkerMapScreen.kt:71-160`). It is never sent to the API. Map tile requests to OpenStreetMap show the area being viewed (section 1.4). |
| FCM token sent to and stored by the server? | **Yes.** `POST notifications/devices/` `{token, platform:"ANDROID"}`. Stored in `DeviceToken` (token, platform, user, created_at, last_seen). Deleted on sign-out, account deletion, admin password reset, and when FCM reports the token invalid. |
| Encrypted in transit? | **Yes.** The release network security config forbids cleartext for every domain. The API, FCM and OSM tiles are all HTTPS. |
| Account deletion? | **Yes, in the app** («حسابي ← حذف حسابي»). Web page `https://wathb.quotefather.com/delete-account/` is live and public (checked 2 Dec 2026). |
| Data "shared" (Google's sense)? | Only the Tech for Palestine (T4P) read-only observer dashboard is a possible case (names, job titles, work and wage status and amounts). **Recommended: declare it as shared** until every active account has accepted consent v2 (section 7). |

---

## 1. Everything the app sends

### 1.1 Transport, headers and clients

- Base URL (release): `https://wathb-api2.onrender.com/api/v1/` (`android/app/build.gradle.kts:75`).
- Main client: OkHttp 4.12.0 + Retrofit 2.11.0 + Gson (`A/data/api/ApiClient.kt:84-102`).
  - `Authorization: Bearer <JWT access token>` on every call while signed in (`ApiClient.kt:34-44`).
  - `User-Agent`: OkHttp's default `okhttp/4.12.0`. No custom header, no device model, OS version, app
    version or device ID is added anywhere (search for `addHeader`/`header(` finds only `Authorization`).
  - Token refresh uses a separate client with the same logging rules (`ApiClient.kt:57-74`,
    `A/data/api/TokenAuthenticator.kt:47-74`).
- Config client: `GET app/config/` on a bare `OkHttpClient()` with no auth header and no parameters
  (`A/data/api/ConfigApi.kt:17-31`). The app compares version codes on the phone and does not send its
  own version (`A/ui/screens/AppUpdateGate.kt:54-96`).
- HTTP logging: `HttpLoggingInterceptor` level is `BODY` only when `BuildConfig.DEBUG`, `NONE` in release
  (`ApiClient.kt:26-32`). Even in debug, `Authorization` is redacted and `code`, `password`,
  `new_password`, `old_password`, `access`, `refresh` are masked (`A/data/api/LogRedaction.kt:3-11`).
  Release logs nothing over HTTP.

### 1.2 Every endpoint and the fields it sends

Gson leaves null fields out of the JSON by default, so optional fields that the UI never fills are not sent.
Only `GET` list/detail calls carry no body. Their path IDs are server-issued record IDs.

**Auth** (`A/data/api/AuthApi.kt`, models in `A/data/api/ApiModels.kt`)

| Endpoint | Fields sent | Data type |
|---|---|---|
| `POST auth/login/` (`AuthApi.kt:10`) | `phone`, `password` (`ApiModels.kt:7-10`) | Phone number; password (credential) |
| `POST auth/register/`, worker (`AuthApi.kt:13`) | `phone`, `password`, `role:"WORKER"`, `full_name`, `consent_version` (`ApiModels.kt:22-28`) | Phone, Name, credential, consent record |
| `POST auth/register/`, business (`AuthApi.kt:16`) | `phone`, `password`, `role:"BUSINESS"`, `legal_name`, `contact_name`, `contact_phone`, `consent_version` (`ApiModels.kt:30-39`). The `email` field exists but `AuthRepository.kt:73-81` never sets it, so it is **never sent** | Phone, Name, credential |
| `POST auth/token/refresh/` (`AuthApi.kt:19`) | `refresh` (JWT) | Auth token |
| `POST auth/logout/` (`AuthApi.kt:22`) | `refresh`, `device_token` (this phone's FCM token, may be null) (`AuthApi.kt:36-39`, `A/data/auth/AuthRepository.kt:116-125`) | Device or other IDs |
| `GET auth/me/` (`AuthApi.kt:25`) | none | |
| `POST auth/delete-account/` (`AuthApi.kt:28`) | `password` (`ApiModels.kt:20`) | credential |
| `POST auth/change-password/` (`AuthApi.kt:31`) | `current_password`, `new_password` (`ApiModels.kt:59-62`) | credential |
| `POST auth/consent/` (`AuthApi.kt`, `acceptConsent`) | `{"consent_version": 2}`. The server stores `consent_version` + `accepted_at` on the user and writes an `AuditEvent` with `ip_address = REMOTE_ADDR` (`backend/accounts/views.py`, `ConsentView`) | Consent record (App activity) |

From 1.1.0 (versionCode 6) the Android consent screen sends `consent_version = 2` at registration
(`A/ui/screens/auth/ConsentScreen.kt`, `CONSENT_VERSION`), with the 18+ box and a link to the policy.
An existing account is asked again only after `CONSENT_REQUIRED_VERSION=2` is set on Render.

**Profiles**

| Endpoint | Fields sent | Data type |
|---|---|---|
| `PATCH workers/profile/` (`A/data/api/WorkersApi.kt:12`) | `full_name`, `location_city`, `location_region`, `is_available` (`ApiModels.kt:122-127`, `A/viewmodels/WorkerProfileViewModel.kt:53-63`) | Name; typed city/area (see 1.4) |
| `PATCH businesses/profile/` (`A/data/api/BusinessProfileApi.kt:12`) | `legal_name`, `trade_name`, `location_address`, `location_city`, `contact_name`, `contact_phone`, `jawwal_pay_wallet` (`ApiModels.kt:145-153`, `A/viewmodels/BusinessProfileViewModel.kt:56-75`) | Name, Address, Phone, Financial (wallet number) |

The worker's wallet number is their registered phone. The server uses `worker.phone` as `worker_wallet`
(`backend/wages/payment_views.py:153`), so the app never sends a separate worker wallet field.

**Jobs** (`A/data/api/JobsApi.kt`)

| Endpoint | Fields sent | Data type |
|---|---|---|
| `GET jobs/` (`:12-17`) | query `page`, optional `city`, optional `work_date` | The city is a filter chosen in the UI. It never comes from GPS |
| `POST jobs/` (`:22`) | `title`, `description`, `location_address`, `location_city`, `work_date`, `start_time`, `end_time`, `num_workers_needed`, `wage_amount` (agorot), `wage_currency`, `wage_basis`, `required_skills`, `attendance_requirements`, `cancellation_policy`, `additional_conditions`, `is_funded` (`ApiModels.kt:156-173`) | User-generated content; Address (job site, typed by the business); Other financial info (wage) |
| `POST jobs/{id}/submit/`, `/publish/`, `/clone/` | none | |
| `POST jobs/{id}/apply/` (`:31-35`) | `cover_note` (optional free text, `ApiModels.kt:176-178`) | User-generated content |
| `PATCH jobs/{id}/applications/{appId}/` (`:42-47`) | `action` ("offer"/"reject") | App activity |
| `POST jobs/{id}/cancel/` (`:49-53`) | `reason` (free text, `ApiModels.kt:476`) | User-generated content |

**Assignments** (`A/data/api/AssignmentsApi.kt`)

| Endpoint | Fields sent | Data type |
|---|---|---|
| `POST assignments/{id}/accept/`, `/decline/`, `/business-complete/` | none | App activity |
| `POST assignments/{id}/attendance/` (`:26-30`) | `work_date`, optional `check_in_time`/`check_out_time`, `notes` (`ApiModels.kt:318-323`). The worker check-in sends only today's date and empty notes (`A/ui/screens/worker/WorkerAssignmentDetailScreen.kt:236`, `A/viewmodels/WorkerAssignmentDetailViewModel.kt:144-150`). **No location is attached.** | App activity; UGC |
| `PATCH …/attendance/{recId}/confirm/`, `/dispute/` | none | App activity |
| `POST assignments/{id}/completion/` (`:47-51`) | `hours_worked`, `notes` (`ApiModels.kt:345-348`) | App activity; UGC |
| `PATCH …/completion/confirm/` | none | |
| `PATCH …/completion/dispute/` (`:56-60`) | `category` (WORKER_NO_SHOW / WORK_INCOMPLETE), `description` (`ApiModels.kt:340-343`) | UGC (dispute text) |
| `POST assignments/{id}/cancel/` (`:62-66`) | `reason` | UGC |

**Wages and payment** (`A/data/api/WagesApi.kt`)

| Endpoint | Fields sent | Data type |
|---|---|---|
| `GET wages/` (`:11-14`) | query `status` | |
| `POST wages/{id}/declare-payment/` (`:19-23`) | `transaction_reference` (Jawwal Pay transaction number, `ApiModels.kt:388-390`). Amount, currency and method are set by the server | Financial info (transaction record) |
| `POST wages/{id}/acknowledge/` (`:25-29`) | `password` **only** when the phone has neither biometrics nor a screen lock, otherwise an empty body (`ApiModels.kt:466-468`, `A/ui/components/WageAcknowledgeGate.kt:32-39`) | credential |
| `POST wages/{id}/dispute-payment/` (`:31-35`) | `category:"PAYMENT_NOT_RECEIVED"`, `description` (`ApiModels.kt:419-422`) | UGC (dispute text) |
| `POST wages/{id}/payment/initiate/` (`:40-41`) | none | |
| `POST wages/{id}/payment/confirm/` (`:43-44`) | `code`, the Jawwal Pay SMS confirmation code (`ApiModels.kt:416-417`). Used only in "automatic" mode. The server relays it once to the provider and never stores, logs or audits it (`backend/wages/payment_views.py:1-7`, `:268-275`). Automatic mode is off by default (`backend/yawmiyati/settings/base.py:185`, `JAWWAL_PAY_AUTOMATIC=False`), and the Jawwal Pay adapter reports itself unavailable. **VERIFY** that the `JAWWAL_PAY_AUTOMATIC` env var on Render is unset or false | Financial info, processed ephemerally |
| `POST wages/{id}/declarations/{decId}/verify/` (admin, `:46-51`) | `action`, `review_notes` | UGC |

**Notifications** (`A/data/api/NotificationsApi.kt`)

| Endpoint | Fields sent | Data type |
|---|---|---|
| `GET notifications/`, `PATCH notifications/{pk}/read/`, `POST notifications/read-all/` | none | App activity (read state) |
| `POST notifications/devices/` (`:21-25`) | `token` (FCM registration token), `platform:"ANDROID"` | Device or other IDs |

**Reports and blocks** (from 1.2.0, versionCode 7; Google Play's User Generated Content policy; server `backend/moderation/`)

| Endpoint | Fields sent | Data type |
|---|---|---|
| `POST moderation/reports/` (worker) | `job` (opportunity id), `reason` (one of five fixed reasons), `note` (optional, at most 500 characters) | Other user-generated content (reason and note); App interactions (the report event) |
| `POST moderation/reports/` (business) | `application` (applicant's application id), `reason`, `note`, `block` (true/false) | Other user-generated content; App interactions |
| `GET moderation/blocks/`, `POST moderation/blocks/` `{job}` (worker), `DELETE moderation/blocks/{id}/` | the opportunity id when blocking | App interactions (block and unblock events) |

The server stores each report (reporter, reported user, opportunity, reason, note, review outcome) and each block (who blocked whom, until it is lifted), and audits every report, block, unblock and admin decision. Reports and blocks are **not shown on the T4P dashboard** and add nothing to what T4P sees. A deleted account's blocks are removed; its reports stay as a moderation record.

**Admin screens** (Wathb staff use the same app; `A/data/api/AdminApi.kt`)

| Endpoint | Fields sent |
|---|---|
| `GET admin/businesses/`, `GET admin/workers/` (`:12-27`) | query `verification_status`, `is_verified`, `search` (free-text search, processed and not stored) |
| `PATCH admin/businesses/{pk}/verify/` (`:17-21`) | `action`, `reason` |
| `PATCH admin/workers/{pk}/verify/` (`:36-40`) | `action` |
| `POST admin/businesses|workers/{pk}/reset-password/` (`:30-34`) | none. The response carries a temporary password that is shown once and never stored |
| `POST admin/businesses/{pk}/jobs/` (`:54-58`) | same body as `POST jobs/` |
| `POST admin/jobs/{id}/publish/` (`:61-65`) | `expected_version`, `reason` |
| `POST admin/disputes/{pk}/resolve/` (`:72-76`) | `resolution_notes` |
| `PATCH wages/{pk}/admin-phone-resolve/` (`:85-89`) | `action`, `notes` |
| `GET admin/reports/`, `POST admin/reports/{id}/resolve/` | `status` filter; `action` (dismiss, cancel_job, suspend_business, deactivate_worker), `note` |

### 1.3 Photos and files

The Android app has **no upload UI and no file picker**. No `GetContent`, `PickVisualMedia`,
`TakePicture`, `@Multipart` or `MultipartBody` appears anywhere in `A/`. Payment-evidence endpoints are
disabled on the server: `PAYMENT_EVIDENCE_ENABLED = False` (`backend/yawmiyati/settings/base.py:163-166`),
and `EvidenceSwitchMixin` answers 410 before any role check (`backend/wages/views.py:222-232`).
The app collects no photos or files.

### 1.4 Location

- **Device location (GPS/network):** read with the platform `LocationManager` (not Google's Fused Location
  provider), only after the worker taps «تحديد موقعي» on the map tab (`WorkerMapScreen.kt:139-160`). It
  uses the last-known fix or one update (`:71-110`) and is stored only in Compose state
  (`workerLat`/`workerLng`, `:122-123`). It centres the map and draws the «موقعك» pin
  (`A/ui/components/OsmMapView.kt:114-123`). **It is never passed to any API call.** Job pins come from a
  fixed city-centroid table keyed on the job's `location_city` text (`A/ui/utils/LocationUtils.kt:5-38`,
  `WorkerMapScreen.kt:165-170`), not from coordinates stored on the server.
- **Job location:** text typed by the business (`location_address`, `location_city` in `POST jobs/`).
  It is not device location.
- **Worker city/area:** text typed by the worker (`location_city`, `location_region`). Google's
  definition of *Approximate location* includes "the city a user is in", so this is declared below.
- **OpenStreetMap tiles (third party, direct from the phone):** osmdroid 6.1.18 with
  `TileSourceFactory.MAPNIK` (`OsmMapView.kt:59`) downloads from `https://tile.openstreetmap.org/`
  (confirmed in the osmdroid 6.1.18 `TileSourceFactory` class). Each tile request reveals:
  - the phone's IP address;
  - `User-Agent: com.wathb.app`, set at `A/YawmiyatiApp.kt:23`;
  - the z/x/y tile coordinates being viewed.

  After «تحديد موقعي» the map recentres on the device position at zoom 11, where one tile is about
  20 km wide, so the OpenStreetMap Foundation can infer the worker's general area from the tiles fetched.
  The job-detail map is centred on the job's city centroid at zoom 15 (`A/ui/screens/worker/JobDetailScreen.kt:207`).
  No coordinates, account data or tokens are sent to OSM. Tiles are cached on the phone by osmdroid.
  Its settings are in the plain SharedPreferences file `osm_prefs` (`YawmiyatiApp.kt:22`).
- **`geo:` intent** «افتح في الخرائط» (`JobDetailScreen.kt:219-224`): hands the job's city-centroid
  coordinates and the job title to whatever maps app the user picks. This is user-initiated and contains
  no device location.

### 1.5 Other things sent directly to third parties

- **WhatsApp support** «تواصل مع الدعم»: opens `https://wa.me/<support number>`
  (`A/ui/components/CommonComponents.kt:78-90`). The number comes from `GET app/config/`. Nothing is
  pre-filled.
- **Business/worker contact:** `tel:` dial intents and `https://wa.me/<other party>`
  (`A/ui/screens/business/BusinessAssignmentDetailScreen.kt:168-177`,
  `A/ui/screens/worker/WorkerAssignmentDetailScreen.kt:188-197`; admin dial in
  `A/ui/screens/admin/AdminDisputesScreen.kt:241,278` and `AdminBusinessDetailScreen.kt:106-107`).
  These are user-initiated and fall under Google's user-initiated exemption.
- **Google Play listing:** `market://details?id=com.wathb.app` (`AppUpdateGate.kt:99-109`).
- **Firebase / Google Play services:** see section 2.

---

## 2. Every SDK in the release build

From `deps-release.txt` (top-level entries at the line numbers given). "Collects/transmits" means data
leaving the device because of the library.

| Library (version) | deps line | Collects / transmits data? |
|---|---|---|
| **Firebase Messaging** 24.0.3 (BoM 33.5.1) | 687-693 | **Yes, to Google, as a service provider.** Registers the app with FCM and gets a registration token. See 2.1 |
| ├ firebase-installations 18.0.0 (+ -interop) | 744-753 | **Yes, to Google.** Creates a Firebase Installation ID (FID) and sends it with app/package identifiers to Firebase Installations. Required by FCM |
| ├ firebase-datatransport 18.2.0, transport-runtime/api/backend-cct 3.1.x, firebase-encoders(-json/-proto) | 717-740 | The pipeline Firebase uses for "Firelog" client events. firebase-messaging logs FCM delivery events through it **only if BigQuery delivery-metrics export is enabled** (2.1). It is not enabled. No other component in this app uses it |
| ├ firebase-measurement-connector 19.0.0 | 755-757 | Interface only. It forwards events to Google Analytics **if** `firebase-analytics` is present, and it is not. Sends nothing |
| ├ firebase-iid-interop 17.1.0, firebase-common(-ktx) 21.0.0, firebase-components, firebase-annotations | 694-716, 741-743 | Plumbing. firebase-common adds an SDK-version "heartbeat" header (`x-firebase-client`) to the Installations/FCM calls above. Nothing on its own |
| ├ play-services-cloud-messaging 17.2.0 | 764-766 | The Google Play services side of FCM (receives pushes). Same Google data flow as FCM |
| ├ play-services-stats 17.0.2 | 767-778 | Play services connection bookkeeping on the device. The app makes no calls to it |
| **play-services-auth-api-phone** 18.1.0 (+ base 18.5.0, basement 18.4.0, tasks 18.2.0) | 622-686 | SMS User Consent API (`A/ui/components/SmsCodeConsent.kt:22-65`). Google Play services shows its own prompt. If the user allows, the app receives **that one SMS** on the device, extracts a 4-8 digit code into the code field, and never stores or logs it. No READ_SMS / RECEIVE_SMS permission. Nothing is sent to Google or Wathb by the API itself. The extracted code goes to Wathb only via `payment/confirm/` (1.2) |
| **osmdroid-android** 6.1.18 | 820 | **Yes, to the OpenStreetMap Foundation:** tile downloads (IP, User-Agent `com.wathb.app`, tile coordinates). See 1.4 |
| **OkHttp** 4.12.0, **Retrofit** 2.11.0, converter-gson, **Gson** 2.11.0, Okio 3.9.0 | 604-621 | Transport only, to the Wathb API. No telemetry |
| logging-interceptor 4.12.0 | 618 | Level NONE in release (1.1). Writes to Logcat only in debug builds |
| **Coil** 2.7.0 (coil-compose, coil-base, accompanist-drawablepainter) | 782-819 | **Unused.** There is no `AsyncImage`/`ImageRequest` in `A/`, and `thumbnail_url` (`ApiModels.kt:99`) is never displayed. It fetches nothing. You could remove it |
| **androidx.biometric** 1.1.0 | 821 | On-device BiometricPrompt (`A/data/auth/BiometricHelper.kt:12-47`), used for «فتح بالبصمة» and wage acknowledgement. No biometric data reaches the app or the network |
| **androidx.security:security-crypto** 1.1.0-alpha06 (+ Tink 1.8.0) | 907-911 | Local encryption of the session tokens (6.3). No network |
| **androidx.datastore-preferences** 1.1.1 | 856 | **Unused** in code (no `dataStore` usage). No network |
| AndroidX / Compose / Navigation / Lifecycle / Kotlin / coroutines / profileinstaller / emoji2 / startup | rest | UI and runtime. No data collection. `profileinstaller` only installs ART profiles on the device |

**Not present anywhere in the release classpath:** `firebase-analytics`,
`play-services-measurement*`, `firebase-crashlytics`, `sentry`, `bugsnag`, `appcenter`, Facebook,
AppsFlyer, Adjust, Mixpanel, Amplitude, `play-services-ads*`, `play-services-ads-identifier`,
`play-services-location`. A case-insensitive search of `deps-release.txt` for
analytics/crashlytics/sentry/measurement/ads-identifier finds only `firebase-measurement-connector`
(the interface above).

### 2.1 Does firebase-messaging send telemetry to Google?

- **Auto-init:** the merged manifest has no `firebase_messaging_auto_init_enabled` meta-data
  (`merged-release-manifest.xml:79-84` holds only `default_notification_channel_id` and
  `default_notification_icon`). Auto-init is therefore **on**. The FID and FCM token are created on first
  app start, even before sign-in. The token reaches Wathb's server only after sign-in (section 3).
- **Delivery metrics:** `com.google.firebase.messaging.MessagingAnalytics` (in the 24.0.3 jar) uploads
  `FCM_CLIENT_EVENT_LOGGING` events through datatransport only when
  `delivery_metrics_exported_to_big_query_enabled` is true (manifest meta-data or
  `setDeliveryMetricsExportToBigQuery`). It is not in the manifest, and the code never calls the setter
  (searched `A/`). Default is false, so **no delivery metrics are sent**.
- **Analytics events (Scion):** only logged when `firebase-analytics` is linked **and** the message
  carries `google.c.a.e=1`. Analytics is not linked, and the server builds plain HTTP v1 messages without
  it (`backend/notifications/push.py:146-152`). **None sent.**
- **What Google does receive:** FID, FCM registration token, app package/signing-cert identifiers, app and
  SDK versions, and the IP address. These are needed to deliver pushes, and Google processes them as
  Wathb's service provider. **VERIFY** against Google's own list at
  https://firebase.google.com/docs/android/play-data-disclosure (FCM and Firebase Installations
  entries). It should say "Device or other IDs, App functionality", and any further type it lists for FCM
  should be added to the table in section 8.

---

## 3. FCM tokens

**App side**
- Token obtained with `FirebaseMessaging.getInstance().token` (`A/data/push/PushTokens.kt:28-38`).
- It is sent to Wathb only while signed in (`PushTokens.kt:41-51`) at these points:
  - after login (`AuthRepository.kt:32`);
  - after registration (`AuthRepository.kt:58`, `:86`);
  - on every app start with a saved session (`A/YawmiyatiApp.kt:25`);
  - when FCM rotates the token (`A/data/push/WathbMessagingService.kt:25-27`).
- The token is never logged (`PushTokens.kt:20`).
- It is registered whether or not the user allowed notifications (the Android 13+ prompt only controls
  display, `WathbMessagingService.kt:45-47`).
- Logout sends the token as `device_token` (`AuthRepository.kt:116-125`).

**Server side**
- `notifications.DeviceToken` (`backend/notifications/models.py:61-71`) stores:
  - `user` (FK, CASCADE);
  - `token` (unique, ≤512 chars);
  - `platform` (ANDROID/IOS);
  - `created_at`;
  - `last_seen` (auto-updated on each re-registration).

  Nothing else: no device model, no IP.
- Registered by `DeviceTokenView.post` with `update_or_create`. A token moves to whoever signs in on that
  phone (`backend/notifications/views.py:152-167`).

**Deleted when**

| Event | Code |
|---|---|
| Sign-out (that device's token. If an old app sends none, all of the user's tokens) | `backend/accounts/views.py:238-254` |
| Account deletion (all tokens) | `backend/accounts/deletion.py:165` |
| Admin password reset (all tokens) | `backend/accounts/passwords.py:43` |
| FCM answers 404/UNREGISTERED | `backend/notifications/push.py:160-167` |
| `DELETE notifications/devices/` (the app does not call it) | `backend/notifications/views.py:169-174` |
| User row deleted (CASCADE). Not normally reached, because deletion anonymises the row instead | `models.py:64` |

A user's **own** password change does **not** remove device tokens
(`backend/accounts/passwords.py:49-58`).

**What goes to Google in each push**
- The title is cut before the first colon, so it carries no names or amounts.
- The body is a fixed sentence.
- The data payload holds `notification_id`, `type`, `related_model`, `related_id`.

(`backend/notifications/push.py:38-56`, `:146-152`.)

---

## 4. Crash reporting, analytics and logging

**App**
- No crash reporter or analytics (section 2).
- Release HTTP logging is off (1.1).
- One `Log.w` prints an unknown status string to Logcat (`A/ui/utils/StatusLabels.kt:15`). It stays on
  the device and contains no personal data.
- Small local files, none of them sent anywhere:
  - `push_prefs` (flag `asked_notifications`, `A/navigation/NavGraph.kt:381-388`);
  - `osm_prefs` (osmdroid settings);
  - the encrypted session prefs (6.3).

**Server**
- Production logs go to stdout at WARNING/ERROR level only (`backend/yawmiyati/settings/production.py:45-70`).
- Gunicorn runs without `--access-logfile` (`docs/WATHB_COMPLETE_REFERENCE.md:724`), so there is no
  per-request access log.
- Render's own HTTP request logs, which include `clientIP`, are a Pro-plan feature. The workspace is
  Hobby (`docs/ROADMAP.md:131-139`; confirmed by the owner, 1 Dec 2026). If it is upgraded, the policy
  must change first, as that roadmap note says.
- `AuditEvent.ip_address` (`backend/audit/models.py:20`) is set from `request.META["REMOTE_ADDR"]` for
  these app-user actions:
  - consent (`accounts/views.py:308`);
  - password change (`:285`);
  - admin password reset (`:316`);
  - admin job actions (`backend/jobs/views.py:147-150`).

  Behind Render's proxy `REMOTE_ADDR` is the proxy's internal address, not the phone's. **VERIFY** by
  looking at a recent `consent_accepted`/`password_changed` row (admin app audit log, or the database;
  Django admin is off in production). It should be a private 10.x/172.x address. The owner's production
  check on 1 Dec 2026 found internal addresses for app actions.
- Observer web sessions use `X-Forwarded-For` (`backend/observers/audit.py:4-17`). That records the
  observer's real IP, for observers only, never app users.
- Login rate limiting keys on the client IP (DRF `get_ident`, which reads `X-Forwarded-For`) and on a
  SHA-256 of the phone (`backend/accounts/views.py:28-44`). These live only in Django's in-process cache
  for the 1-minute window and are processed ephemerally.
- `last_login` is updated on each token issue (`SIMPLE_JWT["UPDATE_LAST_LOGIN"]: True`,
  `backend/yawmiyati/settings/base.py:147`).
- The business wallet-change audit stores a **masked** wallet (`backend/accounts/serializers.py:194-201`).

---

## 5. Permissions in the merged release manifest

| Permission (`merged-release-manifest.xml` line) | Declared by | Why / when used |
|---|---|---|
| `INTERNET` (11) | app (`AndroidManifest.xml:4`); also firebase-installations, transport-backend-cct, play-services-cloud-messaging | API, FCM, map tiles |
| `ACCESS_NETWORK_STATE` (12) | app (`:5`); also firebase-messaging, transport-runtime/-cct, firebase-installations, cloud-messaging | Connectivity checks by Firebase/datatransport schedulers |
| `ACCESS_FINE_LOCATION` (13), `ACCESS_COARSE_LOCATION` (14) | app (`:6-7`) | Only on tap of «تحديد موقعي» on the worker map, to show the worker's own pin. Requested at `WorkerMapScreen.kt:127-157`. Used on the device only (1.4). Foreground only. No background location permission |
| `POST_NOTIFICATIONS` (16) | app (`:9`); also firebase-messaging | Android 13+ prompt, asked **once after sign-in**. This is the permission launcher at `A/navigation/NavGraph.kt:376-390` (shown from `:91` when signed in and no password change is pending). That launcher is not for location |
| `USE_BIOMETRIC` (17), `USE_FINGERPRINT` (18) | androidx.biometric 1.1.0 | BiometricPrompt for «فتح بالبصمة» and wage acknowledgement (`BiometricHelper.kt:14`, `BIOMETRIC_WEAK or DEVICE_CREDENTIAL`) |
| `WAKE_LOCK` (19) | firebase-messaging, play-services-cloud-messaging | Lets FCM finish handling a message that arrives while the device sleeps |
| `com.google.android.c2dm.permission.RECEIVE` (20) | firebase-messaging, play-services-cloud-messaging | Receive FCM messages |
| `com.wathb.app.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION` (22-26, signature) | androidx.core 1.13.1 | Protects runtime-registered receivers that are not exported (`ContextCompat.registerReceiver`). Not a user permission |

`uses-feature` location.network/gps/telephony/wifi with `required="false"` (33-44) come from osmdroid's
manifest. They do not filter devices.

**Fixed in 1.1.0 (commit 10ecbe6):** «تحديد موقعي» used to request `ACCESS_FINE_LOCATION` alone, which
Android 12+ ignores. It now requests FINE and COARSE together; with approximate only it uses the network
provider. Checked on the emulator: the dialog shows precise and approximate. The location still never
leaves the device, so the Data safety answers do not change.

---

## 6. Security practices

### 6.1 Encryption in transit

- Release `network_security_config.xml`: `cleartextTrafficPermitted="false"` in `base-config`, system
  CAs only, and no `domain-config` (`android/app/src/main/res/xml/network_security_config.xml:8-14`).
  Cleartext is blocked for **every** domain. The API, the OSM tiles (`https://tile.openstreetmap.org/`)
  and FCM are all HTTPS.
- The debug-only override allows cleartext to `localhost` and `10.0.2.2`
  (`android/app/src/debug/res/xml/network_security_config.xml:12-15`). It is not in release.
- The server forces HTTPS with HSTS, using `SECURE_SSL_REDIRECT`, HSTS 1 year and `SECURE_PROXY_SSL_HEADER`
  (`backend/yawmiyati/settings/production.py:15-23`). The database connection uses `sslmode=require`
  by default (`:41-43`).
- Answer **Yes** to "Is all of the user data collected by your app encrypted in transit?".

### 6.2 Deletion

The in-app path is «حسابي ← حذف حسابي»:
- worker: `A/ui/screens/worker/WorkerProfileScreen.kt:220,238`;
- business: `A/ui/screens/business/BusinessProfileScreen.kt:271,289`.

It calls `POST auth/delete-account/` with the password (`AuthRepository.kt:98-110`). The server
refuses with 409 while assignments, unsettled wages or open disputes exist
(`backend/accounts/deletion.py:25-53`, `backend/accounts/views.py:344-368`). It also refuses 5 times per
hour per user (`base.py:132`).

**Removed or blanked** (`backend/accounts/deletion.py:70-173`):
- Every user:
  - phone (replaced by `deleted-<hex>`);
  - email;
  - password (made unusable);
  - all notifications;
  - all FCM device tokens;
  - all refresh tokens (blacklisted).

  The account is also set to inactive and unverified, and `deleted_at` is set.
- Worker:
  - `full_name` (becomes «مستخدم محذوف»);
  - city and region;
  - skills;
  - experience;
  - `national_id_hash`;
  - availability;
  - pending applications (withdrawn);
  - every cover note.
- Business:
  - `contact_name`;
  - `contact_phone`;
  - `jawwal_pay_wallet`;
  - `location_address`;
  - open jobs (cancelled; pending applicants are notified).

**Kept:**
- assignments, attendance and completion records with their notes;
- wage obligations and payment declarations, including `transaction_reference`;
- disputes with their text;
- cancellation reasons;
- job listings, including the job title, description and **job-site `location_address`**;
- business `legal_name`, `trade_name`, `registration_number`, `location_city`;
- `AuditEvent` rows, which are immutable (`backend/audit/models.py:27-33`). Their actor FK still points
  to the anonymised user row.

Web deletion:
- The page `https://wathb.quotefather.com/delete-account/` (source `docs/delete-account.md`,
  `site/delete-account/`) describes the in-app path plus an email request to abd@quotefather.com
  answered within 30 days. It is live and needs no sign-in (checked 2 Dec 2026).
- Play Console asks for this URL.

### 6.3 Storage on the device

- Access token, refresh token, role and the «فتح بالبصمة» flag are kept in
  **EncryptedSharedPreferences** `yawmiyati_secure_prefs`, encrypted with AES-256-SIV keys and AES-256-GCM
  values under an Android Keystore `MasterKey` (`A/data/auth/TokenManager.kt:8-18`). Sign-out clears them
  (`:54-62`).
- The temporary admin-issued password is held in memory only (`A/data/auth/PasswordChange.kt`).
- The SMS code and passwords are never persisted.
- Backups are off:
  - `android:allowBackup="false"` (`android/app/src/main/AndroidManifest.xml:13`);
  - `data_extraction_rules.xml` excludes every domain from cloud backup and device transfer
    (`android/app/src/main/res/xml/data_extraction_rules.xml:8-31`).

### 6.4 On the server

- Passwords are stored hashed with Django's default hasher (PBKDF2-SHA256) via `set_password`
  (`backend/accounts/models.py:25`).
- JWT lifetimes: access 15 min, refresh 7 days, rotated and blacklisted (`base.py:138-151`).

---

## 7. Who receives data

| Recipient | What | Google classification |
|---|---|---|
| **The other party** (business ↔ worker) | Worker name and phone go to the business once the worker applies (`backend/jobs/serializers.py:85-110`). Business name and phone go to the worker once offered (`backend/assignments/serializers.py:7-11`). Cover notes, attendance and completion notes, and wage records are visible to both | Not "sharing". The transfer follows a user-initiated action (apply/offer) that users expect |
| **Wathb admins** (staff, same app or Django admin) | Everything needed for verification, disputes and support | The developer itself, not sharing |
| **T4P observer dashboard** (Tech for Palestine, read-only web) | **Named** level: business `legal_name`, worker `full_name`, job title, job/task/wage status, wage amount, work date, registration date, per-business job and per-worker task counts (`backend/observers/views.py:141-197`, `backend/observers/metrics.py:85-153`). **Pseudonymised** level shows «عامل #12»/«منشأة #3» and no job titles. **Aggregate** level shows totals only. **Never shown:** phone numbers, IDs, wallets, transaction numbers, dispute text, addresses (`metrics.py:1-10`; checked against templates and views) | **Possibly sharing.** T4P is a third party and is not processing for Wathb. Google exempts transfers made with prominent in-app disclosure and consent. Consent v2 discloses T4P (`backend/accounts/consent.py`; Android 1.1.0 `ConsentScreen.kt`), but accounts that accepted v1 did not see it, and `CONSENT_REQUIRED_VERSION` defaults to 1 (`base.py`) until it is raised on release day. **Recommendation: declare Shared** for Name, Other financial info, Other user-generated content (job titles) and App interactions (work status). Revisit once v2 is required for everyone. Aggregate and pseudonymised levels are anonymous and need nothing |
| **Render** (hosting: web service + PostgreSQL) | All server data | Service provider, not sharing. Region: Oregon, United States (the owner's production check, 1 Dec 2026), as the policy says |
| **Google / Firebase** | FCM token, FID, push title/fixed body/IDs (2.1, 3) | Service provider, not sharing |
| **OpenStreetMap Foundation** | IP, User-Agent `com.wathb.app`, viewed tile coordinates (1.4) | A map tile provider serving the app. Treat as service provider, not sharing. The location question is discussed in section 8 |
| **Jawwal Pay** (only if automatic mode is ever switched on) | payer/payee wallet numbers, amount, the SMS code (relayed once) (`backend/wages/payment_views.py:216-243`) | Payment processor, so a service provider. **Not active today** (`base.py:185`) |
| **WhatsApp / dialer / maps app** | Whatever the user chooses to send after tapping a link | User-initiated, not sharing |
| **Email provider** | The backend sends **no** email: no `EMAIL_BACKEND`, `send_mail` or `EmailMessage` in `backend/` (excluding `.venv`). Observer set-password links are returned to the admin, not mailed (`backend/observers/api.py:99-101`). Only the support mailbox abd@quotefather.com receives what users choose to write | Not app data collection |

---

## 8. Draft answers for the Data safety form

### 8.1 Overview questions

| Form question | Draft answer |
|---|---|
| Does your app collect or share any of the required user data types? | **Yes** |
| Is all of the user data collected by your app encrypted in transit? | **Yes** (6.1) |
| Which account creation methods does your app support? | **Username and password**. The username is the phone number. No OAuth, no SMS-OTP login |
| Delete account URL | `https://wathb.quotefather.com/delete-account` (**VERIFY** live) |
| Do you provide a way for users to request that their data is deleted? | **Yes**: in-app «حسابي ← حذف حسابي», plus the web page / email |
| Can users request deletion of some data without deleting the account? (optional) | **VERIFY / owner's choice.** Users can edit or blank their own profile fields in the app. There is no other partial-deletion flow except emailing abd@quotefather.com. Answer Yes only if you will honour such emails |
| Does your app use advertising ID? (App content → Advertising ID) | **No** |
| Independent security review | **No** |

### 8.2 Data types

**Approximate location (owner's decision, 3 Dec 2026):** the city and area a worker types in «حسابي»
(`location_city`, `location_region`), and a business's city, are declared as **Approximate location**,
collected, not shared, optional, for App functionality. The device's own location is never sent.

Legend: **Coll.** collected, **Shr.** shared, **Eph.** processed ephemerally, **Req/Opt** required
or optional.

**Location**

| Type | Coll. | Shr. | Eph. | Req/Opt | Purposes | Notes |
|---|---|---|---|---|---|---|
| Approximate location | **Yes** (owner's decision, 3 Dec 2026) | No | No | Optional | App functionality | This is the worker's **typed** city/area (`location_city`, `location_region`) and the business city. Google's definition names "the city a user is in". It is **not** device location. If you consider typed city text only part of "Address", you could answer No. The conservative answer is Yes |
| Precise location | **No** | No | | | | GPS stays on the device (1.4). OSM tile requests at zoom ≥11 reveal only the viewed area at tile level. This does not fit "precise" location under Google's definitions, so No |

**Personal info**

| Type | Coll. | Shr. | Eph. | Req/Opt | Purposes | Notes |
|---|---|---|---|---|---|---|
| Name | **Yes** | **Yes** (T4P, see 7) | No | Required | App functionality, Account management | Worker `full_name`, business `legal_name`/`trade_name`/`contact_name`. Shared-with purpose for T4P: **VERIFY** wording; "Analytics" fits programme monitoring best |
| Email address | **No** | | | | | The Android app never sends email (`AuthRepository.kt:73-81`). Observer emails are web-only staff/partner accounts |
| User IDs | **Yes** | No | No | Required | Account management, App functionality | The account (phone used as login name plus the server UUID carried in the JWT) |
| Address | **Yes** | No | No | Optional | App functionality | Business `location_address` (often the owner's home, per `deletion.py:121-124`) and job-site `location_address`. Required to post a job, not to use the app |
| Phone number | **Yes** | No | No | Required | App functionality, Account management, Fraud prevention/security/compliance | Login phone, business `contact_phone`. Visible to the other party only after apply/offer (user-initiated). Rate limiting uses a phone hash |
| Race and ethnicity, Political or religious beliefs, Sexual orientation | No | | | | | |
| Other info | **No** | | | | | `national_id_hash` exists on the model but no endpoint sets it (`backend/accounts/models.py:80-85`; no API caller) |

**Financial info**

| Type | Coll. | Shr. | Eph. | Req/Opt | Purposes | Notes |
|---|---|---|---|---|---|---|
| User payment info | **Yes** | No | No | Optional | App functionality | Business Jawwal Pay wallet number (`jawwal_pay_wallet`). The worker wallet is the phone already declared. The Jawwal Pay SMS code (automatic mode only, currently off) is relayed and never stored. If automatic mode is enabled, that part is ephemeral |
| Purchase history | **No** | | | | | Wathb sells nothing. Wage transfers are declared under Other financial info. Ticking this too would be harmless if a reviewer asks |
| Credit score | No | | | | | |
| Other financial info | **Yes** | **Yes** (T4P: wage amounts and payment status) | No | Required | App functionality, Fraud prevention/security/compliance | Wage amount/currency/basis, payment declarations, `transaction_reference`, acknowledgement/dispute status. Transaction numbers are never shown to T4P |

**Health and fitness:** No / No.

**Messages**

| Type | Coll. | Notes |
|---|---|---|
| Emails | No | |
| SMS or MMS | **No** | The SMS User Consent message is read on the device only. Only the extracted code can leave, and only in automatic payment mode, where it is declared as payment info above. Google exempts data accessed only on the device |
| Other in-app messages | **No** | There is no chat. The free-text notes are declared as user-generated content. If you prefer, cover notes (worker → business) could also be ticked here. Not required |

**Photos and videos:** Photos No, Videos No. **Audio files:** No. **Files and docs:** No (1.3).
**Calendar:** No. **Contacts:** No (phone numbers are typed. No contacts permission).

**App activity**

| Type | Coll. | Shr. | Eph. | Req/Opt | Purposes | Notes |
|---|---|---|---|---|---|---|
| App interactions | **Yes** | **Yes** (T4P: job, task and wage statuses and counts) | No | Required | App functionality, Fraud prevention/security/compliance | Apply/offer/accept/cancel, attendance/completion confirmations, notification read state, consent record, `last_login`, the immutable audit log, report and block events (from 1.2.0; not shared with T4P) |
| In-app search history | **No** | | | | | Only the admin worker search sends a query, and it is not stored. If declared, mark it ephemeral |
| Installed apps | No | | | | | |
| Other user-generated content | **Yes** | **Yes** (T4P: job titles, named level only) | No | Optional | App functionality, Fraud prevention/security/compliance | Job title and description, cover notes, attendance and completion notes, cancellation reasons, dispute descriptions, admin notes, report reasons and notes (from 1.2.0; not shared with T4P) |
| Other actions | No | | | | | Covered by App interactions |

**Web browsing:** No.

**App info and performance**

| Type | Coll. | Notes |
|---|---|---|
| Crash logs | **No** | No crash SDK |
| Diagnostics | **No** | **VERIFY** against the Firebase disclosure page (2.1). If it lists diagnostics for FCM or Installations, tick it with purpose App functionality, not shared |
| Other app performance data | **No** | Same check |

**Device or other IDs**

| Type | Coll. | Shr. | Eph. | Req/Opt | Purposes | Notes |
|---|---|---|---|---|---|---|
| Device or other IDs | **Yes** | No | No | Required | App functionality | FCM registration token (sent to Wathb and stored, section 3) and the Firebase Installation ID (to Google as service provider). Registration happens automatically, so users cannot opt out |

### 8.3 If you decide T4P is not "sharing"

The four "Shr. = Yes" cells above would all become No:
- Name;
- Other financial info;
- App interactions;
- Other user-generated content.

Justify it only if every active account has accepted consent v2, which discloses T4P. The apps ship it
from Android 1.1.0 (and the current iPhone build); it covers every account only once
`CONSENT_REQUIRED_VERSION=2` is set on Render. Until then, declare it as shared. Test data (the Google
review accounts and the pre-trial test businesses) never appears on the dashboard.

---

## 9. Mismatches between the code and the privacy policy (`docs/privacy-policy.md`)

The policy was not edited. Items are ordered by importance.

1. **SMS verification code.** The policy says: "we never ask for or store your wallet password or
   verification code" (`privacy-policy.md:25`, `:101`). The app has a screen that sends the Jawwal Pay
   SMS code to Wathb (`WagesApi.kt:43-44`, `SmsCodeConsent.kt`), and the server relays it to the provider.
   It is never stored, so the "store" part holds, but "never ask for" does not hold whenever automatic
   mode is on. The mode is off today (`base.py:185`). Reword the policy before enabling it.
2. **Privacy policy link inside the Android app: fixed in 1.1.0.** «سياسة الخصوصية» under «حسابي»
   (workers and businesses) and in the consent's 18+ line, both opening https://wathb.quotefather.com/privacy.
3. **The in-app consent text (v2): fixed in place on 3 Dec 2026.** No real account had accepted v2
   (the owner's production check: 15 real accounts, all on v1). v2 now says deletion is done from
   «حسابي ← حذف حسابي» in the app or by contacting support, and names job titles on the T4P line. The
   server, Android and iPhone copies are identical (checked by `accounts/tests/test_consent_v2.py`).
4. **Job-site addresses on deletion: fixed (commit 05c395a).** Deleting a business now also clears
   `JobListing.location_address` on every job it posted and in the terms copies on applications and tasks
   (`accounts/deletion.py`, `_clear_job_addresses`). Only the city stays; no coordinates are stored.
5. **Observer dashboard scope: job titles now in the policy** (3 Dec 2026: "the names of businesses and
   workers, job titles, and the status of work and wages"). The named level also shows wage amounts,
   work dates and registration dates (`backend/observers/views.py:172-197`), read as part of "the status
   of work and wages".
6. **Passwords: fixed in the policy** (3 Dec 2026): «تُحفظ بصيغة مُجزّأة (hash) لا يمكن قراءتها» /
   "stored hashed and cannot be read", in both places in each language.
7. **Map provider and location.** The policy says location "is never sent to our servers" (`:23`,
   `:99`). That is true, but tile requests let OpenStreetMap infer the general area being viewed
   (1.4). "Maps" is listed among service providers (`:48`, `:117`), so this is consistent but not
   explicit. Optionally add one sentence.
8. **Email provider listed but unused by the app.** The policy lists "email" among service providers
   (`:48`, `:117`). The backend sends no email. This is harmless if it refers to the support mailbox.
9. **Not mentioned in the policy, but done:** IP address in some audit rows (proxy address per 4,
   **VERIFY**). Consent version and date are also recorded. `last_login` is also stored. Nothing here
   needs a Data safety change.
10. **Hosting region.** The policy says "servers in the United States": Oregon, confirmed by the owner's
    production check on 1 Dec 2026.

---

## 10. VERIFY checklist before submitting

1. ~~`/delete-account` live~~: done, checked 2 Dec 2026 (6.2).
2. Render: workspace still on Hobby, so no request logs with `clientIP` (4). Region Oregon (7).
3. Render env: `JAWWAL_PAY_AUTOMATIC` unset or false (1.2, 9.1).
4. A recent `AuditEvent.ip_address` for an app action is a private proxy address (4).
5. Google's Firebase Play data-disclosure page entries for FCM and Firebase Installations match 2.1 and
   8.2 (Device or other IDs. Add anything else they list).
6. Decide on T4P sharing (7, 8.3) and the purpose label ("Analytics" suggested).
7. ~~Approximate location for typed cities~~: decided, **Yes**. The city and area a worker types
   (`location_city`, `location_region`) count as Approximate location (8.2). Still open: the optional
   partial-deletion question (8.1).
8. ~~Consent v2 and a privacy-policy link in the app~~: done in 1.1.0 (9.2, 9.3).
9. ~~«تحديد موقعي» on Android 12+~~: fixed in 1.1.0 (section 5).
10. Re-run this audit if the dependency tree changes. In particular, adding `firebase-analytics`,
    Crashlytics, `play-services-location` or anything that brings in `AD_ID` changes the answers.
