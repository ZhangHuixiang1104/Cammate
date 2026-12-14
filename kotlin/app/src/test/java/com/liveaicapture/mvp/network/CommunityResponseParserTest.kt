package com.liveaicapture.mvp.network

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

class CommunityResponseParserTest {
    @Test fun postKeepsRelaySummaryAndDefaults() {
        val post = CommunityResponseParser.parsePost("""{"id":7,"caption":"hello","liked_by_me":true,"relay_parent_summary":{"id":3,"image_url":"/image/3"}}""")
        assertEquals(7, post.id)
        assertEquals("hello", post.caption)
        assertEquals("normal", post.postType)
        assertEquals(3, post.relayParentSummary?.id)
        assertEquals("/image/3", post.relayParentSummary?.imageUrl)
    }

    @Test fun missingJobFieldsKeepExistingDefaults() {
        val job = CommunityResponseParser.parseCreativeJob("""{"job_id":8,"status":"succeeded","composed_image_base64":"image"}""")
        assertEquals(8, job.jobId)
        assertEquals("succeeded", job.status)
        assertEquals(100, job.priority)
        assertEquals("image", job.composedImageBase64)
        assertNull(job.nextRetryAt)
    }

    @Test fun ambiguousGenerationKeepsItsRecoveryCode() {
        val job = CommunityResponseParser.parseCreativeJob("""{"job_id":8,"status":"failed","error_code":"image_outcome_unknown"}""")
        assertEquals("image_outcome_unknown", job.errorCode)
        assertEquals("failed", job.status)
    }

    @Test fun postArraySkipsNonObjectEntries() {
        val posts = CommunityResponseParser.parsePostsArray(JsonArray(listOf(
            JsonNull, JsonPrimitive("noise"), buildJsonObject { put("id", 9) },
        )))
        assertEquals(listOf(9), posts.map { it.id })
        assertFalse(posts.first().likedByMe)
    }
}
