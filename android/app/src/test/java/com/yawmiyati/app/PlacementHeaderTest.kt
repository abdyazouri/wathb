package com.yawmiyati.app

import com.yawmiyati.app.data.api.ApiClient
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import java.util.concurrent.TimeUnit

/** Every request carries `X-Wathb-Placements: 1` (docs/PLACEMENTS_ISOLATION.md): the lists may include placement items. */
class PlacementHeaderTest {
    private val server = MockWebServer()

    @Before fun setUp() { server.start() }
    @After fun tearDown() { server.shutdown() }

    @Test fun `the placements header is sent on every request, with the value 1`() {
        server.enqueue(MockResponse().setResponseCode(200).setBody("[]"))
        server.enqueue(MockResponse().setResponseCode(200).setBody("{}"))
        val client = OkHttpClient.Builder().addInterceptor(ApiClient.placementsInterceptor).build()

        client.newCall(Request.Builder().url(server.url("/api/assignments/")).build()).execute().close()
        client.newCall(Request.Builder().url(server.url("/api/app/rules/")).build()).execute().close()

        val first = server.takeRequest(2, TimeUnit.SECONDS)!!
        val second = server.takeRequest(2, TimeUnit.SECONDS)!!
        assertEquals("X-Wathb-Placements", ApiClient.PLACEMENTS_HEADER)
        assertEquals("1", first.getHeader(ApiClient.PLACEMENTS_HEADER))
        assertEquals("1", second.getHeader(ApiClient.PLACEMENTS_HEADER))
        assertEquals(1, first.headers.values(ApiClient.PLACEMENTS_HEADER).size)  // once, never duplicated
    }
}
