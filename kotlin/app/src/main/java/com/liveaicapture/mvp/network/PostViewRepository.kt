package com.liveaicapture.mvp.network

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/** A real detail-page impression, independent from image loading and prefetch. */
internal class PostViewRepository {
    private val client = OkHttpClient.Builder().connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(10, TimeUnit.SECONDS).build()
    suspend fun record(server: String, token: String, postId: Int) = withContext(Dispatchers.IO) {
        val request = Request.Builder().url("${server.trimEnd('/')}/community/posts/$postId/view")
            .header("Authorization", "Bearer $token").post(ByteArray(0).toRequestBody()).build()
        client.newCall(request).execute().use { if (!it.isSuccessful) throw IOException("view event: ${it.code}") }
    }
}
