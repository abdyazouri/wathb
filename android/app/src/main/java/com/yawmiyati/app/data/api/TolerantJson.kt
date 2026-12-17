package com.yawmiyati.app.data.api

import com.google.gson.Gson
import com.google.gson.GsonBuilder
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.TypeAdapter
import com.google.gson.TypeAdapterFactory
import com.google.gson.annotations.SerializedName
import com.google.gson.internal.bind.TypeAdapters
import com.google.gson.reflect.TypeToken
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonWriter
import kotlin.reflect.KProperty1
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import kotlin.reflect.full.memberProperties
import kotlin.reflect.full.primaryConstructor
import kotlin.reflect.jvm.javaField

/**
 * A missing, null or new field never breaks a whole screen, but a default is never invented where it could mislead
 * (same rule as iOS TolerantDecoding), for the app's own models:
 * - a display-only text (DisplayOnly: a label, title, name, note, description, message, reason, address…) that is
 *   missing, null or of another JSON type reads "";
 * - a field the Kotlin model declares with a default keeps it only when the server leaves it out entirely, never
 *   when it is null or mistyped, never for money, and never when marked @Required: a default is kept only on the
 *   safe side (it hides a button or a screen, like show = false or canRespond = false), never one that skips a step
 *   (consent, password change, phone verification, the forced update, the wallet a wage goes to, a block);
 * - anything else that is non-null in Kotlin (money amounts, IDs, states, flags, dates, counts, lists, objects) and
 *   missing, null or of another type is never defaulted (Gson alone would leave 0 or null): the screen shows
 *   «ردّ غير متوقع من الخادم.» with the key path. A worker never sees a wage of 0 ₪ because a field changed.
 * New fields are ignored as before.
 */
object TolerantJson : TypeAdapterFactory {
    val gson: Gson by lazy { GsonBuilder().registerTypeAdapterFactory(this).create() }

    private const val PACKAGE = "com.yawmiyati.app."
    private val PATH = Regex("""path \$\.([A-Za-z0-9_]+)(?![.\[A-Za-z0-9_])""")

    override fun <T> create(gson: Gson, type: TypeToken<T>): TypeAdapter<T>? {
        val raw = type.rawType
        if (!raw.name.startsWith(PACKAGE) || raw.isEnum || raw.isInterface || raw.isPrimitive ||
            raw.getAnnotation(Metadata::class.java) == null) return null
        val delegate = gson.getDelegateAdapter(this, type)
        val fields = Fields.of(raw)
        return object : TypeAdapter<T>() {
            override fun write(out: JsonWriter, value: T?) = delegate.write(out, value)

            override fun read(reader: JsonReader): T? {
                val tree: JsonElement = TypeAdapters.JSON_ELEMENT.read(reader)
                if (tree.isJsonNull) return null
                val obj = tree as? JsonObject ?: return delegate.fromJsonTree(tree)
                for (f in fields) {
                    if (f.nullable || f.displayOnly) continue
                    val value = obj.get(f.json)
                    // Absent: a declared default stands (the model's meaning for "not sent"), unless it is money.
                    // Null: never, whatever the declaration.
                    if (value == null && !f.mayDefault) throw DecodingErrors.missing(raw, f.json)
                    if (value != null && value.isJsonNull) throw DecodingErrors.missing(raw, f.json)
                }
                var current: JsonObject = obj
                repeat(30) {
                    try {
                        return delegate.fromJsonTree(current)?.also { fill(gson, it as Any, fields) }
                    } catch (e: JsonParseException) {
                        if (e is DecodingException) throw e  // a nested model's own
                        // The field named in Gson's path; without one (a number that is not one), the first field
                        // whose removal lets the object read.
                        val name = PATH.find(e.message.orEmpty())?.groupValues?.get(1)?.takeIf { current.has(it) }
                            ?: current.keySet().firstOrNull { key ->
                                runCatching { delegate.fromJsonTree(current.deepCopy().apply { remove(key) }) }.isSuccess
                            } ?: throw DecodingErrors.unreadable(raw, "?", e)
                        val field = fields.firstOrNull { it.json == name }
                        if (field == null || !field.displayOnly) throw DecodingErrors.unreadable(raw, name, e)
                        current = current.deepCopy().apply { remove(name) }  // a display-only text: read as ""
                    }
                }
                throw DecodingErrors.unreadable(raw, "?", null)
            }
        }
    }

    private fun fill(gson: Gson, value: Any, fields: List<Fields.Info>) {
        for (f in fields) {
            if (f.nullable || !f.mayDefault) continue
            val field = f.property.javaField ?: continue
            field.isAccessible = true
            if (field.get(value) != null) continue
            defaultFor(gson, field.type, field.genericType)?.let { field.set(value, it) }
        }
    }

    private fun defaultFor(gson: Gson, type: Class<*>, generic: java.lang.reflect.Type): Any? = when {
        type == String::class.java -> ""
        List::class.java.isAssignableFrom(type) || Collection::class.java.isAssignableFrom(type) -> emptyList<Any>()
        Map::class.java.isAssignableFrom(type) -> emptyMap<Any, Any>()
        type == java.lang.Boolean::class.java -> false
        type.name.startsWith(PACKAGE) && !type.isEnum -> runCatching { gson.fromJson<Any>("{}", generic) }.getOrNull()
        else -> null
    }

    /** A model's fields: JSON name, Kotlin nullability, and whether a default may stand in for it. */
    object Fields {
        class Info(val property: KProperty1<*, *>, val json: String, val nullable: Boolean, val displayOnly: Boolean,
                   val declaredDefault: Boolean, val required: Boolean) {
            val mayDefault: Boolean
                get() = !required && (displayOnly || (declaredDefault && !DisplayOnly.isMoney(property.name)))
        }

        private val cache = java.util.concurrent.ConcurrentHashMap<Class<*>, List<Info>>()

        fun of(raw: Class<*>): List<Info> = cache.getOrPut(raw) {
            val k = raw.kotlin
            val optional = k.primaryConstructor?.parameters.orEmpty().filter { it.isOptional }.mapNotNull { it.name }.toSet()
            k.memberProperties.mapNotNull { p ->
                val field = p.javaField ?: return@mapNotNull null
                if (java.lang.reflect.Modifier.isStatic(field.modifiers) || java.lang.reflect.Modifier.isTransient(field.modifiers)) return@mapNotNull null
                val json = field.getAnnotation(SerializedName::class.java)?.value ?: field.name
                val required = field.getAnnotation(Required::class.java) != null
                Info(p, json, p.returnType.isMarkedNullable,
                     !required && field.type == String::class.java && DisplayOnly.allows(p.name), p.name in optional,
                     required)
            }
        }
    }
}

/** A field the server must always send (a contract test checks it): never a default, even a declared one. */
@Target(AnnotationTarget.FIELD)
@Retention(AnnotationRetention.RUNTIME)
annotation class Required

/** The fields that may read "" (same lists as iOS DisplayOnly): texts only shown, never money. */
object DisplayOnly {
    val endings = listOf("display", "label", "title", "name", "note", "notes", "description", "text", "message",
        "reason", "detail", "subtitle", "hint", "city", "address", "comment", "error", "problem", "sender")
    val money = listOf("amount", "wage", "share", "fee", "total", "balance", "price", "cost", "credit", "money",
        "paid", "due", "refund", "budget")

    fun isMoney(name: String) = name.lowercase().let { k -> money.any { k.contains(it) } }

    fun allows(name: String): Boolean = name.lowercase().let { k -> endings.any { k.endsWith(it) } } && !isMoney(name)
}

/**
 * An answer that cannot be read. Workers and businesses see «ردّ غير متوقع من الخادم.» with a short code they can send
 * us ("A-3F9A2C", the same for the same path, FNV-1a); the admin screens (AdminRepository) and Debug builds show the key
 * path; the log has the path under the code.
 */
class DecodingException(val path: String, cause: Throwable? = null) :
    JsonParseException(DecodingErrors.text(path, DecodingErrors.showPath), cause) {
    val code: String get() = DecodingErrors.code(path)
}

object DecodingErrors {
    const val MESSAGE = "ردّ غير متوقع من الخادم."

    /** Debug builds show the path on every screen. */
    var showPath: Boolean = runCatching { com.yawmiyati.app.BuildConfig.DEBUG }.getOrDefault(false)

    fun missing(model: Class<*>, field: String) = log(DecodingException("حقل ناقص: \$.$field (${model.simpleName})"))

    fun unreadable(model: Class<*>, field: String, cause: Throwable?) =
        log(DecodingException("قيمة غير صالحة: \$.$field (${model.simpleName})", cause))

    fun text(path: String, withPath: Boolean) =
        if (withPath) "$MESSAGE\n$path" else "$MESSAGE\nرمز الخطأ: ${code(path)}"

    fun code(path: String): String {
        var hash = 2166136261L
        for (b in path.toByteArray(Charsets.UTF_8)) hash = ((hash xor (b.toLong() and 0xFF)) * 16777619L) and 0xFFFFFFFFL
        return "A-" + "%06X".format(java.util.Locale.ROOT, hash and 0xFFFFFF)
    }

    private fun log(e: DecodingException): DecodingException {
        runCatching { android.util.Log.w("WathbDecoding", "Unreadable answer ${e.code}: ${e.path}") }
        ErrorReporter.report(e.code, e.path)
        return e
    }

    /** The admin screens: always the path. */
    fun adminMessage(e: Throwable): String? {
        if (e is DecodingException) return text(e.path, true)
        if (e !is JsonParseException && e !is IllegalStateException) return null
        val detail = e.message.orEmpty().substringAfter("Exception: ").take(200)
        return if (detail.isBlank()) MESSAGE else "$MESSAGE\n$detail"
    }
}

/**
 * An answer the app could not read is reported to the server (POST app/errors/): the code the user sees, the endpoint
 * and key path, the platform and the app version. No personal data. Once per code per run; the server rate-limits and
 * deletes them after 30 days. On only once the app has started (ApiClient.init): never from the JVM tests.
 */
object ErrorReporter {
    @Volatile var enabled = false
    /** The endpoint being read on this thread (set by ApiClient's interceptor; OkHttp reads and parses on one thread). */
    val endpoint = ThreadLocal<String?>()
    private val sent = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()

    fun report(code: String, path: String) {
        if (!enabled || !sent.add(code)) return
        val where = endpoint.get().orEmpty()
        val body = com.google.gson.JsonObject().apply {
            addProperty("code", code); addProperty("path", path); addProperty("endpoint", where)
            addProperty("platform", "android")
            addProperty("app_version", "${com.yawmiyati.app.BuildConfig.VERSION_NAME} (${com.yawmiyati.app.BuildConfig.VERSION_CODE})")
        }.toString()
        Thread {
            runCatching {
                val request = okhttp3.Request.Builder()
                    .url(com.yawmiyati.app.BuildConfig.API_BASE_URL + "app/errors/")
                    .post(body.toRequestBody("application/json".toMediaType()))
                    .build()
                okhttp3.OkHttpClient().newCall(request).execute().close()
            }
        }.start()
    }
}
