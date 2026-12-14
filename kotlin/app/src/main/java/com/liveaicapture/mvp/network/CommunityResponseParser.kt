package com.liveaicapture.mvp.network

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/** Converts server JSON to transport models; performs no network requests. */
internal object CommunityResponseParser {
    private val json = Json { ignoreUnknownKeys = true }

    fun parsePostsArray(array: JsonArray): List<CommunityPostDto> {
        return array.mapNotNull { item ->
            val obj = item as? JsonObject ?: return@mapNotNull null
            parsePost(obj.toString())
        }
    }

    fun parsePost(raw: String): CommunityPostDto {
        val obj = json.parseToJsonElement(raw).jsonObject
        val relayParent = (obj["relay_parent_summary"] as? JsonObject)?.let {
            CommunityRelayParentDto(
                id = it["id"]?.jsonPrimitive?.intOrNull ?: 0,
                userNickname = it["user_nickname"]?.jsonPrimitive?.contentOrNull.orEmpty(),
                placeTag = it["place_tag"]?.jsonPrimitive?.contentOrNull.orEmpty(),
                sceneType = it["scene_type"]?.jsonPrimitive?.contentOrNull.orEmpty(),
                imageUrl = it["image_url"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            )
        }
        return CommunityPostDto(
            id = obj["id"]?.jsonPrimitive?.intOrNull ?: 0,
            userId = obj["user_id"]?.jsonPrimitive?.intOrNull ?: 0,
            userNickname = obj["user_nickname"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            feedbackId = obj["feedback_id"]?.jsonPrimitive?.intOrNull,
            imageUrl = obj["image_url"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            sceneType = obj["scene_type"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            placeTag = obj["place_tag"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            rating = obj["rating"]?.jsonPrimitive?.intOrNull ?: 0,
            reviewText = obj["review_text"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            caption = obj["caption"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            postType = obj["post_type"]?.jsonPrimitive?.contentOrNull ?: "normal",
            sourceType = obj["source_type"]?.jsonPrimitive?.contentOrNull ?: "feedback_flow",
            likeCount = obj["like_count"]?.jsonPrimitive?.intOrNull ?: 0,
            commentCount = obj["comment_count"]?.jsonPrimitive?.intOrNull ?: 0,
            likedByMe = obj["liked_by_me"]?.jsonPrimitive?.contentOrNull == "true" ||
                obj["liked_by_me"]?.jsonPrimitive?.toString() == "true",
            styleTemplatePostId = obj["style_template_post_id"]?.jsonPrimitive?.intOrNull,
            relayParentSummary = relayParent,
            imageWidth = obj["image_width"]?.jsonPrimitive?.intOrNull,
            imageHeight = obj["image_height"]?.jsonPrimitive?.intOrNull,
            createdAt = obj["created_at"]?.jsonPrimitive?.intOrNull?.toLong() ?: 0L,
        )
    }

    fun parseLike(raw: String): CommunityLikeResult {
        val obj = json.parseToJsonElement(raw).jsonObject
        return CommunityLikeResult(
            postId = obj["post_id"]?.jsonPrimitive?.intOrNull ?: 0,
            liked = obj["liked"]?.jsonPrimitive?.contentOrNull == "true" ||
                obj["liked"]?.jsonPrimitive?.toString() == "true",
            likeCount = obj["like_count"]?.jsonPrimitive?.intOrNull ?: 0,
        )
    }

    fun parseCommentsArray(array: JsonArray): List<CommunityCommentDto> {
        return array.mapNotNull { item ->
            val obj = item as? JsonObject ?: return@mapNotNull null
            parseComment(obj.toString())
        }
    }

    fun parseComment(raw: String): CommunityCommentDto {
        val obj = json.parseToJsonElement(raw).jsonObject
        return CommunityCommentDto(
            id = obj["id"]?.jsonPrimitive?.intOrNull ?: 0,
            postId = obj["post_id"]?.jsonPrimitive?.intOrNull ?: 0,
            userId = obj["user_id"]?.jsonPrimitive?.intOrNull ?: 0,
            userNickname = obj["user_nickname"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            text = obj["text"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            createdAt = obj["created_at"]?.jsonPrimitive?.intOrNull?.toLong() ?: 0L,
            canDelete = obj["can_delete"]?.jsonPrimitive?.contentOrNull == "true" ||
                obj["can_delete"]?.jsonPrimitive?.toString() == "true",
        )
    }

    fun parseRemakeGuide(raw: String): CommunityRemakeGuideDto {
        val obj = json.parseToJsonElement(raw).jsonObject
        val templatePost = parsePost((obj["template_post"] ?: JsonObject(emptyMap())).toString())
        return CommunityRemakeGuideDto(
            templatePost = templatePost,
            shotScript = obj["shot_script"]?.jsonArray.orEmpty().map { it.jsonPrimitive.contentOrNull.orEmpty() },
            cameraHint = obj["camera_hint"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            poseHint = obj["pose_hint"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            framingHint = obj["framing_hint"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            timingHint = obj["timing_hint"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            alignmentChecks = obj["alignment_checks"]?.jsonArray.orEmpty()
                .map { it.jsonPrimitive.contentOrNull.orEmpty() },
            implementationStatus = obj["implementation_status"]?.jsonPrimitive?.contentOrNull ?: "ready",
            placeholderNotes = obj["placeholder_notes"]?.jsonArray.orEmpty()
                .map { it.jsonPrimitive.contentOrNull.orEmpty() },
        )
    }

    fun parseRemakeAnalysis(raw: String): CommunityRemakeAnalysisDto {
        val obj = json.parseToJsonElement(raw).jsonObject
        return CommunityRemakeAnalysisDto(
            templatePostId = obj["template_post_id"]?.jsonPrimitive?.intOrNull ?: 0,
            poseScore = obj["pose_score"]?.jsonPrimitive?.contentOrNull?.toFloatOrNull() ?: 0f,
            framingScore = obj["framing_score"]?.jsonPrimitive?.contentOrNull?.toFloatOrNull() ?: 0f,
            alignmentScore = obj["alignment_score"]?.jsonPrimitive?.contentOrNull?.toFloatOrNull() ?: 0f,
            mismatchHints = obj["mismatch_hints"]?.jsonArray.orEmpty()
                .map { it.jsonPrimitive.contentOrNull.orEmpty() },
            implementationStatus = obj["implementation_status"]?.jsonPrimitive?.contentOrNull ?: "ready",
            placeholderNotes = obj["placeholder_notes"]?.jsonArray.orEmpty()
                .map { it.jsonPrimitive.contentOrNull.orEmpty() },
        )
    }

    fun parseCompose(raw: String, requestId: String): CommunityComposeResult {
        val obj = json.parseToJsonElement(raw).jsonObject
        return CommunityComposeResult(
            imageBase64 = obj["composed_image_base64"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            provider = obj["provider"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            model = obj["model"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            implementationStatus = obj["implementation_status"]?.jsonPrimitive?.contentOrNull ?: "ready",
            compareInputBase64 = obj["compare_input_base64"]?.jsonPrimitive?.contentOrNull,
            placeholderNotes = obj["placeholder_notes"]?.jsonArray.orEmpty()
                .map { it.jsonPrimitive.contentOrNull.orEmpty() },
            requestId = requestId,
        )
    }

    fun parseCreativeJob(raw: String): CommunityCreativeJobDto {
        val obj = json.parseToJsonElement(raw).jsonObject
        return CommunityCreativeJobDto(
            jobId = obj["job_id"]?.jsonPrimitive?.intOrNull ?: 0,
            jobType = obj["job_type"]?.jsonPrimitive?.contentOrNull ?: "compose",
            status = obj["status"]?.jsonPrimitive?.contentOrNull ?: "queued",
            progress = obj["progress"]?.jsonPrimitive?.intOrNull ?: 0,
            priority = obj["priority"]?.jsonPrimitive?.intOrNull ?: 100,
            retryCount = obj["retry_count"]?.jsonPrimitive?.intOrNull ?: 0,
            maxRetries = obj["max_retries"]?.jsonPrimitive?.intOrNull ?: 0,
            nextRetryAt = obj["next_retry_at"]?.jsonPrimitive?.intOrNull?.toLong(),
            startedAt = obj["started_at"]?.jsonPrimitive?.intOrNull?.toLong(),
            heartbeatAt = obj["heartbeat_at"]?.jsonPrimitive?.intOrNull?.toLong(),
            leaseExpiresAt = obj["lease_expires_at"]?.jsonPrimitive?.intOrNull?.toLong(),
            cancelReason = obj["cancel_reason"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            implementationStatus = obj["implementation_status"]?.jsonPrimitive?.contentOrNull ?: "ready",
            provider = obj["provider"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            model = obj["model"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            composedImageBase64 = obj["composed_image_base64"]?.jsonPrimitive?.contentOrNull,
            compareInputBase64 = obj["compare_input_base64"]?.jsonPrimitive?.contentOrNull,
            placeholderNotes = obj["placeholder_notes"]?.jsonArray.orEmpty()
                .map { it.jsonPrimitive.contentOrNull.orEmpty() },
            errorMessage = obj["error_message"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            requestId = obj["request_id"]?.jsonPrimitive?.contentOrNull.orEmpty(),
            createdAt = obj["created_at"]?.jsonPrimitive?.intOrNull?.toLong() ?: 0L,
            updatedAt = obj["updated_at"]?.jsonPrimitive?.intOrNull?.toLong() ?: 0L,
            finishedAt = obj["finished_at"]?.jsonPrimitive?.intOrNull?.toLong(),
            errorCode = obj["error_code"]?.jsonPrimitive?.contentOrNull.orEmpty(),
        )
    }
}
