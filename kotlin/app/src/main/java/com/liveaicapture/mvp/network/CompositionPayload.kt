package com.liveaicapture.mvp.network

import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

/** Private gallery scene or community reference: exactly one source. */
internal fun compositionPayload(
    referencePostId: Int?, referenceImageBase64: String?, people: List<String>,
    strength: Float, creativePrompt: String,
): String {
    val hasPost = referencePostId != null
    val hasUploadedScene = !referenceImageBase64.isNullOrBlank()
    require(hasPost != hasUploadedScene) { "请选择一张本地或社区场景图" }
    require(referencePostId == null || referencePostId > 0)
    require(people.size in 1..2 && people.all { it.isNotBlank() })
    return buildJsonObject {
        referencePostId?.let { put("reference_post_id", JsonPrimitive(it)) }
        referenceImageBase64?.takeIf { it.isNotBlank() }?.let { put("reference_image_base64", JsonPrimitive(it)) }
        if (people.size == 1) put("person_image_base64", JsonPrimitive(people[0]))
        else {
            put("person_a_image_base64", JsonPrimitive(people[0]))
            put("person_b_image_base64", JsonPrimitive(people[1]))
        }
        put("strength", JsonPrimitive(strength.coerceIn(0f, 1f)))
        put("require_cloud", JsonPrimitive(true))
        put("creative_prompt", JsonPrimitive(creativePrompt.take(4000)))
    }.toString()
}
