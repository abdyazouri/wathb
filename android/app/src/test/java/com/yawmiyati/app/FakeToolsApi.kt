package com.yawmiyati.app

import com.yawmiyati.app.data.api.AdminToolsApi
import java.lang.reflect.Proxy

/**
 * An AdminToolsApi that answers every call with [answer] (method name, arguments without the continuation), so a
 * repository's requests can be checked without a server. A suspend method may return its value directly.
 */
internal fun fakeToolsApi(answer: (String, List<Any?>) -> Any?): AdminToolsApi =
    Proxy.newProxyInstance(AdminToolsApi::class.java.classLoader, arrayOf(AdminToolsApi::class.java)) { _, method, args ->
        answer(method.name, args.orEmpty().dropLast(1))
    } as AdminToolsApi
