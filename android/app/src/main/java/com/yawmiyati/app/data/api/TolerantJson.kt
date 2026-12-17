package com.yawmiyati.app.data.api

import com.google.gson.Gson
import com.google.gson.GsonBuilder
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.TypeAdapter
import com.google.gson.TypeAdapterFactory
import com.google.gson.internal.bind.TypeAdapters
import com.google.gson.reflect.TypeToken
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonWriter
import kotlin.reflect.full.memberProperties
import kotlin.reflect.jvm.javaField

/**
 * A missing, null or mistyped field never breaks a whole screen (same rule as iOS TolerantDecoding): for the app's own
 * models, a field of another JSON type is dropped and read again, and a non-null Kotlin field the server left out or
 * sent as null gets a sensible default ("" / 0 / false / empty list or map / a model with its own defaults). Gson
 * already ignores new fields. What still cannot be read keeps Gson's message with its path ($.a.b), which the admin
 * screens show under «ردّ غير متوقع من الخادم.».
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
        return object : TypeAdapter<T>() {
            override fun write(out: JsonWriter, value: T?) = delegate.write(out, value)

            override fun read(reader: JsonReader): T? {
                val tree: JsonElement = TypeAdapters.JSON_ELEMENT.read(reader)
                if (tree.isJsonNull) return null
                var current = tree
                repeat(30) {
                    try {
                        return delegate.fromJsonTree(current)?.also { fill(gson, it as Any) }
                    } catch (e: JsonParseException) {
                        val obj = current as? JsonObject ?: throw e
                        // The field named in Gson's path; without a path (a number that is not one), the first field
                        // whose removal lets the object read.
                        val field = PATH.find(e.message.orEmpty())?.groupValues?.get(1)?.takeIf { obj.has(it) }
                            ?: obj.keySet().firstOrNull { key ->
                                runCatching { delegate.fromJsonTree(obj.deepCopy().apply { remove(key) }) }.isSuccess
                            } ?: throw e
                        current = obj.deepCopy().apply { remove(field) }  // read without it: its default below
                    }
                }
                return delegate.fromJsonTree(current)?.also { fill(gson, it as Any) }
            }
        }
    }

    /** Non-null Kotlin properties Gson left null get a default. */
    fun fill(gson: Gson, value: Any) {
        for (p in value::class.memberProperties) {
            if (p.returnType.isMarkedNullable) continue
            val field = p.javaField ?: continue
            if (java.lang.reflect.Modifier.isStatic(field.modifiers)) continue
            field.isAccessible = true
            if (field.get(value) != null) continue
            defaultFor(gson, field.type, field.genericType)?.let { field.set(value, it) }
        }
    }

    private fun defaultFor(gson: Gson, type: Class<*>, generic: java.lang.reflect.Type): Any? = when {
        type == String::class.java -> ""
        List::class.java.isAssignableFrom(type) || Collection::class.java.isAssignableFrom(type) -> emptyList<Any>()
        Map::class.java.isAssignableFrom(type) -> emptyMap<Any, Any>()
        type == java.lang.Integer::class.java -> 0
        type == java.lang.Long::class.java -> 0L
        type == java.lang.Double::class.java -> 0.0
        type == java.lang.Boolean::class.java -> false
        type.name.startsWith(PACKAGE) && !type.isEnum -> runCatching { gson.fromJson<Any>("{}", generic) }.getOrNull()
        else -> null
    }
}

/** «ردّ غير متوقع من الخادم.» with the exact path, for the admin screens. */
object DecodingErrors {
    const val MESSAGE = "ردّ غير متوقع من الخادم."

    fun adminMessage(e: Throwable): String? {
        if (e !is JsonParseException && e !is IllegalStateException) return null
        val detail = e.message?.substringAfter("Exception: ")?.take(200).orEmpty()
        return if (detail.isBlank()) MESSAGE else "$MESSAGE\n$detail"
    }
}
