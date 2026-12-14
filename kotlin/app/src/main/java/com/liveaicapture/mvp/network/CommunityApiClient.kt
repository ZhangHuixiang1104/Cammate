package com.liveaicapture.mvp.network

import com.liveaicapture.mvp.network.CommunityResponseParser.parsePostsArray
import com.liveaicapture.mvp.network.CommunityResponseParser.parsePost
import com.liveaicapture.mvp.network.CommunityResponseParser.parseLike
import com.liveaicapture.mvp.network.CommunityResponseParser.parseCommentsArray
import com.liveaicapture.mvp.network.CommunityResponseParser.parseComment
import com.liveaicapture.mvp.network.CommunityResponseParser.parseRemakeGuide
import com.liveaicapture.mvp.network.CommunityResponseParser.parseRemakeAnalysis
import com.liveaicapture.mvp.network.CommunityResponseParser.parseCompose
import com.liveaicapture.mvp.network.CommunityResponseParser.parseCreativeJob

import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit

class CommunityApiClient(
    private val httpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(75, TimeUnit.SECONDS)
        .writeTimeout(75, TimeUnit.SECONDS)
        .callTimeout(80, TimeUnit.SECONDS)
        .build(),
) {
    private val json = Json { ignoreUnknownKeys = true }
    private val requestMediaType = "application/json; charset=utf-8".toMediaType()

    suspend fun publishPost(
        serverUrl: String,
        bearerToken: String,
        feedbackId: Int,
        imageBase64: String,
        placeTag: String,
        sceneType: String?,
    ): CommunityPostDto = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_publish_feedback")
        val payload = buildJsonObject {
            put("feedback_id", JsonPrimitive(feedbackId))
            put("image_base64", JsonPrimitive(imageBase64))
            put("place_tag", JsonPrimitive(placeTag.trim()))
            sceneType?.trim()?.lowercase()?.takeIf { it.isNotBlank() }?.let {
                put("scene_type", JsonPrimitive(it))
            }
        }.toString()
        postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/posts",
            payload = payload,
        ).let(::parsePost)
    }

    suspend fun publishDirectPost(
        serverUrl: String,
        bearerToken: String,
        imageBase64: String,
        placeTag: String,
        sceneType: String?,
        caption: String,
        reviewText: String,
        rating: Int?,
        postType: String,
        relayParentPostId: Int?,
        styleTemplatePostId: Int?,
    ): CommunityPostDto = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_publish_direct")
        val payload = buildJsonObject {
            put("image_base64", JsonPrimitive(imageBase64))
            put("place_tag", JsonPrimitive(placeTag.trim()))
            sceneType?.trim()?.lowercase()?.takeIf { it.isNotBlank() }?.let {
                put("scene_type", JsonPrimitive(it))
            }
            put("caption", JsonPrimitive(caption.take(280)))
            put("review_text", JsonPrimitive(reviewText.take(280)))
            rating?.let { put("rating", JsonPrimitive(it.coerceIn(1, 5))) }
            put("post_type", JsonPrimitive(postType.trim().lowercase()))
            relayParentPostId?.let { put("relay_parent_post_id", JsonPrimitive(it)) }
            styleTemplatePostId?.let { put("style_template_post_id", JsonPrimitive(it)) }
        }.toString()
        postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/posts/direct",
            payload = payload,
        ).let(::parsePost)
    }

    suspend fun publishRelayPost(
        serverUrl: String,
        bearerToken: String,
        imageBase64: String,
        placeTag: String,
        sceneType: String?,
        caption: String,
        reviewText: String,
        rating: Int?,
        relayParentPostId: Int,
        styleTemplatePostId: Int?,
    ): CommunityPostDto = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_publish_relay")
        val payload = buildJsonObject {
            put("image_base64", JsonPrimitive(imageBase64))
            put("place_tag", JsonPrimitive(placeTag.trim()))
            sceneType?.trim()?.lowercase()?.takeIf { it.isNotBlank() }?.let {
                put("scene_type", JsonPrimitive(it))
            }
            put("caption", JsonPrimitive(caption.take(280)))
            put("review_text", JsonPrimitive(reviewText.take(280)))
            rating?.let { put("rating", JsonPrimitive(it.coerceIn(1, 5))) }
            put("relay_parent_post_id", JsonPrimitive(relayParentPostId))
            styleTemplatePostId?.let { put("style_template_post_id", JsonPrimitive(it)) }
        }.toString()
        postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/relay/posts",
            payload = payload,
        ).let(::parsePost)
    }

    suspend fun fetchFeed(
        serverUrl: String,
        bearerToken: String,
        offset: Int = 0,
        limit: Int = 20,
    ): CommunityFeedResult = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_feed")
        val base = "${serverUrl.trimEnd('/')}/community/feed".toHttpUrlOrNull()
            ?: throw IOException("invalid server url")
        val url = base.newBuilder()
            .addQueryParameter("offset", offset.toString())
            .addQueryParameter("limit", limit.toString())
            .build()
        val request = Request.Builder()
            .url(url)
            .header("Authorization", "Bearer $bearerToken")
            .header("x-request-id", requestId)
            .get()
            .build()

        httpClient.newCall(request).execute().use { response ->
            val responseRequestId = response.header("x-request-id").orEmpty().ifBlank { requestId }
            val raw = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IOException(parseHttpError(json, raw, response.code, responseRequestId))
            }
            val obj = json.parseToJsonElement(raw).jsonObject
            val items = parsePostsArray(obj["items"]?.jsonArray ?: JsonArray(emptyList()))
            val nextOffset = obj["next_offset"]?.jsonPrimitive?.intOrNull ?: (offset + items.size)
            val hasMore = obj["has_more"]?.jsonPrimitive?.contentOrNull == "true" ||
                obj["has_more"]?.jsonPrimitive?.toString() == "true"
            CommunityFeedResult(items = items, nextOffset = nextOffset, hasMore = hasMore)
        }
    }

    suspend fun fetchRecommendations(
        serverUrl: String,
        bearerToken: String,
        placeTag: String,
        sceneType: String,
        limit: Int = 12,
    ): List<CommunityRecommendationDto> = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_reco")
        val base = "${serverUrl.trimEnd('/')}/community/recommendations".toHttpUrlOrNull()
            ?: throw IOException("invalid server url")
        val builder = base.newBuilder().addQueryParameter("limit", limit.toString())
        placeTag.trim().takeIf { it.isNotBlank() }?.let { builder.addQueryParameter("place_tag", it) }
        sceneType.trim().takeIf { it.isNotBlank() }?.let { builder.addQueryParameter("scene_type", it) }
        val request = Request.Builder()
            .url(builder.build())
            .header("Authorization", "Bearer $bearerToken")
            .header("x-request-id", requestId)
            .get()
            .build()

        httpClient.newCall(request).execute().use { response ->
            val responseRequestId = response.header("x-request-id").orEmpty().ifBlank { requestId }
            val raw = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IOException(parseHttpError(json, raw, response.code, responseRequestId))
            }
            val obj = json.parseToJsonElement(raw).jsonObject
            obj["items"]?.jsonArray.orEmpty().mapNotNull { item ->
                val itemObj = item.jsonObject
                val postObj = itemObj["post"]?.jsonObject ?: return@mapNotNull null
                CommunityRecommendationDto(
                    post = parsePost(postObj.toString()),
                    score = (itemObj["score"]?.jsonPrimitive?.doubleOrNull ?: 0.0).toFloat(),
                    reason = itemObj["reason"]?.jsonPrimitive?.contentOrNull.orEmpty(),
                )
            }
        }
    }

    suspend fun likePost(
        serverUrl: String,
        bearerToken: String,
        postId: Int,
    ): CommunityLikeResult = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_like")
        val raw = postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/posts/$postId/likes",
            payload = "{}",
        )
        parseLike(raw)
    }

    suspend fun unlikePost(
        serverUrl: String,
        bearerToken: String,
        postId: Int,
    ): CommunityLikeResult = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_unlike")
        val request = Request.Builder()
            .url("${serverUrl.trimEnd('/')}/community/posts/$postId/likes")
            .header("Authorization", "Bearer $bearerToken")
            .header("x-request-id", requestId)
            .delete()
            .build()
        httpClient.newCall(request).execute().use { response ->
            val responseRequestId = response.header("x-request-id").orEmpty().ifBlank { requestId }
            val raw = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IOException(parseHttpError(json, raw, response.code, responseRequestId))
            }
            parseLike(raw)
        }
    }

    suspend fun fetchComments(
        serverUrl: String,
        bearerToken: String,
        postId: Int,
        offset: Int = 0,
        limit: Int = 80,
    ): List<CommunityCommentDto> = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_comments")
        val safeOffset = offset.coerceAtLeast(0)
        val safeLimit = limit.coerceIn(1, 80)
        val base = "${serverUrl.trimEnd('/')}/community/posts/$postId/comments".toHttpUrlOrNull()
            ?: throw IOException("invalid server url")
        val url = base.newBuilder()
            .addQueryParameter("offset", safeOffset.toString())
            .addQueryParameter("limit", safeLimit.toString())
            .build()
        val request = Request.Builder()
            .url(url)
            .header("Authorization", "Bearer $bearerToken")
            .header("x-request-id", requestId)
            .get()
            .build()
        httpClient.newCall(request).execute().use { response ->
            val responseRequestId = response.header("x-request-id").orEmpty().ifBlank { requestId }
            val raw = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IOException(parseHttpError(json, raw, response.code, responseRequestId))
            }
            val obj = json.parseToJsonElement(raw).jsonObject
            parseCommentsArray(obj["items"]?.jsonArray ?: JsonArray(emptyList()))
        }
    }

    suspend fun addComment(
        serverUrl: String,
        bearerToken: String,
        postId: Int,
        text: String,
    ): CommunityCommentDto = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_add_comment")
        val payload = buildJsonObject { put("text", JsonPrimitive(text.take(280))) }.toString()
        val raw = postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/posts/$postId/comments",
            payload = payload,
        )
        parseComment(raw)
    }

    suspend fun deleteComment(
        serverUrl: String,
        bearerToken: String,
        commentId: Int,
    ): Boolean = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_delete_comment")
        val request = Request.Builder()
            .url("${serverUrl.trimEnd('/')}/community/comments/$commentId")
            .header("Authorization", "Bearer $bearerToken")
            .header("x-request-id", requestId)
            .delete()
            .build()
        httpClient.newCall(request).execute().use { response ->
            val responseRequestId = response.header("x-request-id").orEmpty().ifBlank { requestId }
            val raw = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IOException(parseHttpError(json, raw, response.code, responseRequestId))
            }
            val obj = json.parseToJsonElement(raw).jsonObject
            val okRaw = obj["ok"]?.jsonPrimitive?.contentOrNull
                ?: obj["ok"]?.jsonPrimitive?.toString().orEmpty()
            okRaw == "true" || okRaw == "1"
        }
    }

    suspend fun deletePost(
        serverUrl: String,
        bearerToken: String,
        postId: Int,
    ): Boolean = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_delete_post")
        val request = Request.Builder()
            .url("${serverUrl.trimEnd('/')}/community/posts/$postId")
            .header("Authorization", "Bearer $bearerToken")
            .header("x-request-id", requestId)
            .delete()
            .build()
        httpClient.newCall(request).execute().use { response ->
            val responseRequestId = response.header("x-request-id").orEmpty().ifBlank { requestId }
            val raw = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IOException(parseHttpError(json, raw, response.code, responseRequestId))
            }
            val obj = json.parseToJsonElement(raw).jsonObject
            val okRaw = obj["ok"]?.jsonPrimitive?.contentOrNull
                ?: obj["ok"]?.jsonPrimitive?.toString().orEmpty()
            okRaw == "true" || okRaw == "1"
        }
    }

    suspend fun fetchRemakeGuide(
        serverUrl: String,
        bearerToken: String,
        templatePostId: Int,
    ): CommunityRemakeGuideDto = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_remake_guide")
        val payload = buildJsonObject { put("template_post_id", JsonPrimitive(templatePostId)) }.toString()
        val raw = postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/remake/guide",
            payload = payload,
        )
        parseRemakeGuide(raw)
    }

    suspend fun analyzeRemake(
        serverUrl: String,
        bearerToken: String,
        templatePostId: Int,
        candidateImageBase64: String,
    ): CommunityRemakeAnalysisDto = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_remake_analyze")
        val payload = buildJsonObject {
            put("template_post_id", JsonPrimitive(templatePostId))
            put("candidate_image_base64", JsonPrimitive(candidateImageBase64))
        }.toString()
        val raw = postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/remake/analyze",
            payload = payload,
        )
        parseRemakeAnalysis(raw)
    }

    suspend fun compose(
        serverUrl: String,
        bearerToken: String,
        referencePostId: Int?,
        personImageBase64: String,
        strength: Float,
        referenceImageBase64: String? = null,
        creativePrompt: String = "",
    ): CommunityComposeResult = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_compose")
        val payload = compositionPayload(referencePostId, referenceImageBase64,
            listOf(personImageBase64), strength, creativePrompt)
        val raw = postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/compose",
            payload = payload,
        )
        parseCompose(raw = raw, requestId = requestId)
    }

    suspend fun createComposeJob(
        serverUrl: String,
        bearerToken: String,
        referencePostId: Int?,
        personImageBase64: String,
        strength: Float,
        referenceImageBase64: String? = null,
        creativePrompt: String = "",
    ): CommunityCreativeJobDto = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_compose_job")
        val payload = compositionPayload(referencePostId, referenceImageBase64,
            listOf(personImageBase64), strength, creativePrompt)
        val raw = postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/compose/jobs",
            payload = payload,
        )
        parseCreativeJob(raw)
    }

    suspend fun cocreateCompose(
        serverUrl: String,
        bearerToken: String,
        referencePostId: Int?,
        personAImageBase64: String,
        personBImageBase64: String,
        strength: Float,
        referenceImageBase64: String? = null,
        creativePrompt: String = "",
    ): CommunityComposeResult = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_cocreate")
        val payload = compositionPayload(referencePostId, referenceImageBase64,
            listOf(personAImageBase64, personBImageBase64), strength, creativePrompt)
        val raw = postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/cocreate/compose",
            payload = payload,
        )
        parseCompose(raw = raw, requestId = requestId)
    }

    suspend fun createCocreateJob(
        serverUrl: String,
        bearerToken: String,
        referencePostId: Int?,
        personAImageBase64: String,
        personBImageBase64: String,
        strength: Float,
        referenceImageBase64: String? = null,
        creativePrompt: String = "",
    ): CommunityCreativeJobDto = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_cocreate_job")
        val payload = compositionPayload(referencePostId, referenceImageBase64,
            listOf(personAImageBase64, personBImageBase64), strength, creativePrompt)
        val raw = postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/cocreate/jobs",
            payload = payload,
        )
        parseCreativeJob(raw)
    }

    suspend fun getCreativeJob(
        serverUrl: String,
        bearerToken: String,
        jobId: Int,
    ): CommunityCreativeJobDto = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_job_get")
        val request = Request.Builder()
            .url("${serverUrl.trimEnd('/')}/community/jobs/$jobId")
            .header("Authorization", "Bearer $bearerToken")
            .header("x-request-id", requestId)
            .get()
            .build()
        httpClient.newCall(request).execute().use { response ->
            val responseRequestId = response.header("x-request-id").orEmpty().ifBlank { requestId }
            val raw = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IOException(parseHttpError(json, raw, response.code, responseRequestId))
            }
            parseCreativeJob(raw)
        }
    }

    suspend fun retryCreativeJob(
        serverUrl: String,
        bearerToken: String,
        jobId: Int,
    ): CommunityCreativeJobDto = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_job_retry")
        val raw = postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/jobs/$jobId/retry",
            payload = "{}",
        )
        parseCreativeJob(raw)
    }

    suspend fun cancelCreativeJob(
        serverUrl: String,
        bearerToken: String,
        jobId: Int,
    ): CommunityCreativeJobDto = withContext(Dispatchers.IO) {
        val requestId = newRequestId("community_job_cancel")
        val raw = postJson(
            serverUrl = serverUrl,
            bearerToken = bearerToken,
            requestId = requestId,
            path = "/community/jobs/$jobId/cancel",
            payload = "{}",
        )
        parseCreativeJob(raw)
    }

    private fun postJson(
        serverUrl: String,
        bearerToken: String,
        requestId: String,
        path: String,
        payload: String,
    ): String {
        val request = Request.Builder()
            .url("${serverUrl.trimEnd('/')}$path")
            .header("Authorization", "Bearer $bearerToken")
            .header("x-request-id", requestId)
            .post(payload.toRequestBody(requestMediaType))
            .build()
        httpClient.newCall(request).execute().use { response ->
            val responseRequestId = response.header("x-request-id").orEmpty().ifBlank { requestId }
            val raw = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IOException(parseHttpError(json, raw, response.code, responseRequestId))
            }
            return raw
        }
    }

}
