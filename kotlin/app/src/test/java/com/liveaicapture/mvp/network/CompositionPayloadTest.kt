package com.liveaicapture.mvp.network

import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test

class CompositionPayloadTest {
    @Test fun gallerySceneDoesNotNeedACommunityPost() {
        val data = Json.parseToJsonElement(compositionPayload(null, "scene", listOf("person"), .5f, "半身自然光")).jsonObject
        assertFalse(data.containsKey("reference_post_id"))
        assertEquals("scene", data["reference_image_base64"]?.jsonPrimitive?.content)
        assertEquals("person", data["person_image_base64"]?.jsonPrimitive?.content)
        assertEquals("半身自然光", data["creative_prompt"]?.jsonPrimitive?.content)
        assertTrue(data["require_cloud"]!!.jsonPrimitive.boolean)
    }

    @Test fun twoPeopleKeepTheirRolesAndTheSameSceneSource() {
        val data = Json.parseToJsonElement(compositionPayload(null, "scene", listOf("personA", "personB"), .5f, "两人合影")).jsonObject
        assertEquals("personA", data["person_a_image_base64"]?.jsonPrimitive?.content)
        assertEquals("personB", data["person_b_image_base64"]?.jsonPrimitive?.content)
        assertEquals("scene", data["reference_image_base64"]?.jsonPrimitive?.content)
    }

    @Test fun communitySceneStaysCompatible() {
        for (unusedUpload in listOf(null, "")) {
            val data = Json.parseToJsonElement(compositionPayload(12, unusedUpload, listOf("person"), .5f, "")).jsonObject
            assertEquals(12, data["reference_post_id"]?.jsonPrimitive?.int)
            assertFalse(data.containsKey("reference_image_base64"))
        }
    }

    @Test fun ambiguousAndMissingScenesAreRejectedBeforeNetworkCalls() {
        for ((id, scene) in listOf(null to null, 12 to "scene")) {
            assertThrows(IllegalArgumentException::class.java) { compositionPayload(id, scene, listOf("person"), .5f, "") }
        }
    }
}
